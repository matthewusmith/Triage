"""Flask app for the Triage analyst web UI.

Local, single-analyst use: `python -m triage webapp` starts it. Each submitted search
maps to a project directory under --projects-dir (see triage.webapp.projects) using
the exact layout `triage init` already produces -- the analyst never manages
"projects" directly, just searches by group name.

Requires ANTHROPIC_API_KEY and TAVILY_API_KEY in the .env of whichever directory this
process is launched from (the same lookup triage.llm.client.get_client() and
triage.ingestion.tavily_search already use for the CLI).
"""

from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, jsonify, request, send_file

from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.export.csv_export import export_all
from triage.ingestion.loader import SUPPORTED_SUFFIXES, load_one
from triage.ingestion.tavily_search import (
    DEFAULT_MAX_RESULTS,
    TavilySearchError,
    parse_report_header,
    resolve_date_params,
)
from triage.llm.client import LLMCallFailure, get_client, request_chat_reply
from triage.llm.prompts import build_chat_system_prompt
from triage.webapp import jobs
from triage.webapp.projects import (
    ensure_project_dir,
    prettify_indicator_name,
    project_paths,
    slugify_group_name,
    write_project_config,
)


def _outlet_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def create_app(projects_root: Path) -> Flask:
    projects_root = Path(projects_root)
    projects_root.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__, static_folder=str(Path(__file__).parent / "static"), static_url_path="")

    def _project_dir(slug: str) -> Path:
        project_dir = projects_root / slug
        config_path, _, _ = project_paths(project_dir)
        if not config_path.exists():
            abort(404, description=f"No project for {slug!r}.")
        return project_dir

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    # --- search + jobs -----------------------------------------------------------

    @app.post("/api/search")
    def api_search():
        body = request.get_json(force=True) or {}
        group = (body.get("group") or "").strip()
        if not group:
            return jsonify({"error": "Group name is required."}), 400

        aliases = [a.strip() for a in body.get("aliases", []) if a.strip()]
        indicators = [
            {"name": i.get("name", "").strip(), "description": i.get("description", "").strip()}
            for i in body.get("indicators", [])
            if i.get("name", "").strip() and i.get("description", "").strip()
        ]
        if not indicators:
            return jsonify({"error": "At least one indicator (name and description) is required."}), 400

        timeframe = body.get("timeframe") or {}
        try:
            date_params = resolve_date_params(
                time_range=timeframe.get("time_range"),
                start_date=timeframe.get("start_date"),
                end_date=timeframe.get("end_date"),
            )
        except TavilySearchError as exc:
            return jsonify({"error": str(exc)}), 400

        project_dir = ensure_project_dir(projects_root, group)
        write_project_config(project_dir, group, aliases, indicators)

        job_id = jobs.start_search_job(project_dir, date_params, max_results=DEFAULT_MAX_RESULTS)
        return jsonify({"job_id": job_id, "project": slugify_group_name(group)})

    @app.get("/api/jobs/<job_id>")
    def api_job_status(job_id):
        job = jobs.get_job(job_id)
        if job is None:
            abort(404)
        return jsonify(job)

    # --- tracked entities (sidebar) ------------------------------------------------

    @app.get("/api/projects")
    def api_projects():
        """Lists every tracked entity for the sidebar -- reopening one costs no LLM
        calls, it's just reading that entity's existing database."""
        entries = []
        for entry in sorted(p for p in projects_root.iterdir() if p.is_dir()):
            config_path, _, db_path = project_paths(entry)
            if not config_path.exists():
                continue
            config = load_project_config(config_path)
            entity = config.entities[0]
            with TriageStore(db_path) as store:
                counts = store.summary_counts()
                runs = store.list_search_runs(entity_name=entity.name)
                # Projects ingested before search_runs existed have no run row at all,
                # and a run interrupted mid-job (e.g. the app was killed) leaves a
                # completed_at of None despite the entity plainly having results --
                # either way, fall back to the newest document's ingestion time rather
                # than reading as "never searched".
                last_run = runs[0] if runs else None
                last_searched_at = (last_run["completed_at"] if last_run else None) or store.latest_ingested_at()
            entries.append({
                "slug": entry.name,
                "name": entity.name,
                "aliases": entity.aliases,
                "indicators": [prettify_indicator_name(i.name) for i in config.indicators],
                "last_searched_at": last_searched_at,
                "last_search_status": last_run["status"] if last_run else None,
                "run_count": len(runs),
                "datapoints_total": counts["datapoints_total"],
            })
        entries.sort(key=lambda p: p["last_searched_at"] or "", reverse=True)
        return jsonify({"projects": entries})

    @app.get("/api/projects/<slug>/runs")
    def api_project_runs(slug):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            rows = store.list_search_runs(entity_name=entity.name)
        runs = [
            {
                "id": r["id"],
                "time_range": r["time_range"],
                "start_date": r["start_date"],
                "end_date": r["end_date"],
                "indicator_names": [
                    prettify_indicator_name(n) for n in (r["indicator_names"] or "").split(",") if n
                ],
                "fetched_count": r["fetched_count"],
                "written_count": r["written_count"],
                "skipped_empty_count": r["skipped_empty_count"],
                "status": r["status"],
                "error_message": r["error_message"],
                "started_at": r["started_at"],
                "completed_at": r["completed_at"],
            }
            for r in rows
        ]
        return jsonify({"runs": runs})

    # --- overview ------------------------------------------------------------------

    @app.get("/api/projects/<slug>/overview")
    def api_overview(slug):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]

        with TriageStore(db_path) as store:
            counts = store.summary_counts()
            indicator_cards = []
            for ind in config.indicators:
                rows = store.datapoints_with_review(entity=entity.name, indicator=ind.name)
                supported = sum(1 for r in rows if r["verification_status"] == "supported")
                flagged = sum(1 for r in rows if r["verification_status"] in ("overstated", "unsupported"))
                reviewed = sum(1 for r in rows if r["review_status"] != "unreviewed")
                summary_row = store.get_indicator_summary(entity.name, ind.name)
                indicator_cards.append({
                    "slug": ind.name,
                    "name": prettify_indicator_name(ind.name),
                    "description": ind.description,
                    "summary": summary_row["summary"] if summary_row else "",
                    "count": len(rows),
                    "supported": supported,
                    "overstated": flagged,
                    "reviewed": reviewed,
                })

            sources: dict[str, dict] = {}
            for r in store.datapoints_with_review(entity=entity.name):
                key = r["filename"]
                if key not in sources:
                    header = parse_report_header(Path(r["filepath"]).read_text(encoding="utf-8"), fallback_title=key)
                    sources[key] = {
                        "filename": key,
                        "title": header["title"],
                        "outlet": _outlet_from_url(header["source"]),
                        "published": header["published"],
                        "count": 0,
                    }
                sources[key]["count"] += 1

            runs = store.list_search_runs(entity_name=entity.name)
            last_run = runs[0] if runs else None

        return jsonify({
            "group": entity.name,
            "aliases": entity.aliases,
            "stats": counts,
            "indicators": indicator_cards,
            "sources": sorted(sources.values(), key=lambda s: s["published"], reverse=True),
            # The most recent Tavily search's timeframe, for the "search criteria"
            # panel -- None for a project predating search_runs tracking (see
            # latest_ingested_at's fallback in /api/projects) or one that's only ever
            # had manual uploads, which deliberately don't add a run row.
            "last_run": {
                "time_range": last_run["time_range"],
                "start_date": last_run["start_date"],
                "end_date": last_run["end_date"],
            } if last_run else None,
            "run_count": len(runs),
        })

    # --- findings --------------------------------------------------------------------

    DEFAULT_PAGE_SIZE = 50

    def _finding_dict(r) -> dict:
        return {
            "id": r["id"],
            "document_id": r["document_id"],
            "indicator": prettify_indicator_name(r["indicator_name"]),
            "indicator_slug": r["indicator_name"],
            "assessment": r["assessment"],
            "evidence_quote": r["evidence_quote"],
            "grounding_status": r["grounding_status"],
            "verification_status": r["verification_status"],
            "verification_note": r["verification_note"],
            "review_status": r["review_status"],
            "review_note": r["review_note"],
            "review_source": r["review_source"],
            "filename": r["filename"],
        }

    @app.get("/api/projects/<slug>/findings")
    def api_findings(slug):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]

        indicator = request.args.get("indicator") or None
        verification = request.args.get("verification") or None
        review = request.args.get("review") or None
        document_id = request.args.get("document_id", type=int)
        sort = request.args.get("sort") or "default"
        page = max(1, request.args.get("page", 1, type=int))
        page_size = max(1, request.args.get("page_size", DEFAULT_PAGE_SIZE, type=int))

        with TriageStore(db_path) as store:
            filter_kwargs = dict(
                entity=entity.name, indicator=indicator, review_status=review, verification_status=verification,
                document_id=document_id,
            )
            total = store.count_datapoints_with_review(**filter_kwargs)
            rows = store.datapoints_with_review(
                **filter_kwargs, sort=sort, limit=page_size, offset=(page - 1) * page_size,
            )
            findings = [_finding_dict(r) for r in rows]
        return jsonify({
            "findings": findings,
            "page": page,
            "page_size": page_size,
            "total": total,
        })

    @app.post("/api/projects/<slug>/findings/<int:datapoint_id>/review")
    def api_set_review(slug, datapoint_id):
        project_dir = _project_dir(slug)
        _, _, db_path = project_paths(project_dir)
        body = request.get_json(force=True) or {}
        status = body.get("status", "unreviewed")
        note = body.get("note", "")
        if status not in ("unreviewed", "confirmed", "dismissed"):
            return jsonify({"error": "status must be unreviewed, confirmed, or dismissed."}), 400
        with TriageStore(db_path) as store:
            store.set_review(datapoint_id, status, note, source="human")
        return jsonify({"ok": True})

    @app.post("/api/projects/<slug>/findings/bulk-review")
    def api_bulk_set_review(slug):
        project_dir = _project_dir(slug)
        _, _, db_path = project_paths(project_dir)
        body = request.get_json(force=True) or {}
        ids = [int(i) for i in body.get("ids", [])]
        status = body.get("status", "unreviewed")
        note = body.get("note", "")
        if status not in ("unreviewed", "confirmed", "dismissed"):
            return jsonify({"error": "status must be unreviewed, confirmed, or dismissed."}), 400
        if not ids:
            return jsonify({"error": "ids must be a non-empty list."}), 400
        with TriageStore(db_path) as store:
            for datapoint_id in ids:
                store.set_review(datapoint_id, status, note, source="human")
        return jsonify({"ok": True, "count": len(ids)})

    # --- confidence-based auto-triage --------------------------------------------------

    @app.get("/api/projects/<slug>/findings/auto-triage")
    def api_auto_triage_preview(slug):
        """Read-only count of datapoints eligible for auto-triage right now, so the
        UI can show 'Auto-confirm N high-confidence findings' before the analyst
        commits to it."""
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            count = len(store.auto_triage_candidates(entity=entity.name))
        return jsonify({"count": count})

    @app.post("/api/projects/<slug>/findings/auto-triage")
    def api_auto_triage_apply(slug):
        """Marks every currently-eligible, still-unreviewed high-confidence finding
        (exact grounding match + supported verification) confirmed with
        review_source='auto_rule' -- an explicit action the analyst triggers, never
        something a pipeline run applies on its own. Never touches a finding a human
        has already reviewed; opening any resulting row and confirming/dismissing it
        by hand overwrites review_source back to 'human'."""
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            count = store.apply_auto_triage(entity=entity.name)
        return jsonify({"ok": True, "count": count})

    # --- documents (for the report reader) -----------------------------------------

    @app.get("/api/projects/<slug>/documents/<int:document_id>")
    def api_document(slug, document_id):
        project_dir = _project_dir(slug)
        _, _, db_path = project_paths(project_dir)
        with TriageStore(db_path) as store:
            row = store.get_document(document_id)
        if row is None:
            abort(404)
        doc = load_one(Path(row["filepath"]))
        header = parse_report_header(doc.text, fallback_title=row["filename"])
        return jsonify({
            "id": row["id"],
            "title": header["title"],
            "source": header["source"],
            "outlet": _outlet_from_url(header["source"]),
            "published": header["published"],
            "body": header["body"],
        })

    # --- chat (ad-hoc Q&A over an entity's own retrieved reports) --------------------

    # Leaves headroom in the context window for conversation history + a real reply,
    # even against a project whose corpus has grown large over many search runs.
    CHAT_DOCUMENT_CHAR_BUDGET = 600_000

    def _chat_documents(store: TriageStore) -> tuple[list, bool]:
        """Loads every successfully-ingested report's full text, most-recently-ingested
        first, stopping once CHAT_DOCUMENT_CHAR_BUDGET is spent. Returns (documents,
        truncated) so the caller can tell the model when it isn't seeing everything."""
        rows = store.ok_documents()
        documents = []
        budget = CHAT_DOCUMENT_CHAR_BUDGET
        for row in rows:
            if row["char_count"] > budget and documents:
                return documents, True
            documents.append(load_one(Path(row["filepath"])))
            budget -= row["char_count"]
        return documents, False

    def _chat_citations(store: TriageStore) -> dict:
        """filename -> {id, title, outlet, published} for every successfully-ingested
        report, regardless of whether it fit under this turn's char budget -- the model
        only ever cites a filename it was actually shown, but the frontend resolves
        that citation into a clickable link against this full index (same title/outlet
        Overview's "Reports returned" already computes, via the same parse_report_header
        used there)."""
        index = {}
        for row in store.ok_documents():
            header = parse_report_header(Path(row["filepath"]).read_text(encoding="utf-8"), fallback_title=row["filename"])
            index[row["filename"]] = {
                "id": row["id"],
                "title": header["title"],
                "outlet": _outlet_from_url(header["source"]),
                "published": header["published"],
            }
        return index

    @app.get("/api/projects/<slug>/chat")
    def api_chat_history(slug):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            rows = store.list_chat_messages(entity.name)
            citations = _chat_citations(store)
        return jsonify({
            "messages": [
                {"role": r["role"], "content": r["content"], "created_at": r["created_at"]} for r in rows
            ],
            "citations": citations,
        })

    @app.post("/api/projects/<slug>/chat")
    def api_chat_send(slug):
        message = ((request.get_json(force=True) or {}).get("message") or "").strip()
        if not message:
            return jsonify({"error": "Message is required."}), 400

        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]

        with TriageStore(db_path) as store:
            store.add_chat_message(entity.name, "user", message)
            history = store.list_chat_messages(entity.name)
            documents, truncated = _chat_documents(store)

            system = build_chat_system_prompt(config, entity.name, documents, truncated=truncated)
            messages = [{"role": r["role"], "content": r["content"]} for r in history]

            try:
                reply_text, usage = request_chat_reply(
                    get_client(), model=config.model.name, system=system, messages=messages, label="chat",
                )
            except LLMCallFailure as exc:
                # The analyst's message is already persisted above -- a failed reply
                # doesn't lose what they asked, just doesn't get an answer yet.
                return jsonify({"error": str(exc)}), 502

            store.log_llm_call(document_id=None, stage="chat", usage=usage)
            reply_id = store.add_chat_message(entity.name, "assistant", reply_text)
            citations = _chat_citations(store)

        return jsonify({
            "reply": {"id": reply_id, "role": "assistant", "content": reply_text},
            "citations": citations,
        })

    @app.post("/api/projects/<slug>/chat/clear")
    def api_chat_clear(slug):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            store.clear_chat(entity.name)
        return jsonify({"ok": True})

    # --- manual report upload --------------------------------------------------------

    @app.post("/api/projects/<slug>/reports")
    def api_upload_reports(slug):
        project_dir = _project_dir(slug)
        _, reports_dir, _ = project_paths(project_dir)
        files = request.files.getlist("files")
        if not files:
            return jsonify({"error": "No files uploaded."}), 400

        saved = []
        for f in files:
            suffix = Path(f.filename).suffix.lower()
            if suffix not in SUPPORTED_SUFFIXES:
                continue
            dest = reports_dir / Path(f.filename).name
            f.save(dest)
            saved.append(dest.name)

        if not saved:
            return jsonify({"error": f"No supported files (allowed: {sorted(SUPPORTED_SUFFIXES)})."}), 400

        job_id = jobs.start_process_job(project_dir)
        return jsonify({"job_id": job_id, "saved": saved})

    # --- export ------------------------------------------------------------------------

    @app.get("/api/projects/<slug>/export")
    def api_export(slug):
        # Downloads only -- a web page can't point the analyst at a folder on disk,
        # so there's no reason to also leave a persistent, silently-overwritten copy
        # in the project directory. The CLI's `triage export` is the deliberately
        # disk-writing counterpart for technical/scripted use.
        project_dir = _project_dir(slug)
        _, _, db_path = project_paths(project_dir)

        buffer = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_dir = Path(tmp_dir)
            with TriageStore(db_path) as store:
                export_all(store, out_dir)
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for name in ("datapoints.csv", "relevance_summary.csv", "relevance_entities.csv"):
                    zf.write(out_dir / name, arcname=name)
        buffer.seek(0)
        return send_file(
            buffer, mimetype="application/zip", as_attachment=True,
            download_name=f"{slug}-triage-export.zip",
        )

    return app
