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
from email.utils import parsedate_to_datetime
import zipfile
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file

from triage import coverage, screening
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.export.csv_export import export_all
from triage.grounding import locate_quote
from triage.ingestion.loader import SUPPORTED_SUFFIXES, load_one
from triage.ingestion.tavily_search import (
    DEFAULT_MAX_RESULTS,
    TavilySearchError,
    parse_report_header,
    resolve_date_params,
)
from triage.llm.client import LLMCallFailure, get_client, request_chat_reply
from triage.llm.prompts import build_chat_system_prompt
from triage.pipeline.reports import load_report_payload
from triage.report_info import outlet_from_url, report_info
from triage.webapp import jobs
from triage.webapp.projects import (
    ensure_project_dir,
    prettify_indicator_name,
    project_paths,
    slugify_group_name,
    write_project_config,
)


_outlet_from_url = outlet_from_url
_report_info = report_info


def _report_priority(progress: dict) -> int:
    """Same three tiers the by_report sort uses (TriageStore._REPORT_PRIORITY_SQL): 0 =
    has an unreviewed flagged finding, 1 = has any unreviewed finding, 2 = all reviewed.
    The Overview lists reports in this order so it matches the order a review session
    will visit them."""
    if progress["flagged_unreviewed"]:
        return 0
    return 1 if progress["reviewed"] < progress["total"] else 2


def _published_timestamp(published: str) -> float:
    """Sort key for a report's Published header ('Sat, 26 Sep 2026 16:00:00 GMT'); reports
    with no usable date sort as the oldest."""
    try:
        return parsedate_to_datetime(published).timestamp()
    except (TypeError, ValueError):
        return 0.0


REPORT_LIST_SORTS = ("needs_review", "newest", "outlet")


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

    def _already_running(job_id: str):
        return jsonify({
            "error": "A run for this group is already in progress. Wait for it to finish, then try again.",
            "job_id": job_id,
        }), 409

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

        # Default on: pausing after relevance (before the costlier extraction/verification
        # calls) so the analyst can see what the model judged relevant before spending
        # them. An analyst who'd rather not stop for it unchecks the box on the form.
        review_before_continue = bool(body.get("review_before_continue", True))

        project_dir = ensure_project_dir(projects_root, group)
        # Refuse before write_project_config: rewriting project.yaml under a run that's
        # already using it would change its entities/indicators mid-flight.
        running = jobs.active_job_id(project_dir)
        if running:
            return _already_running(running)
        write_project_config(project_dir, group, aliases, indicators)

        try:
            job_id = jobs.start_search_job(
                project_dir, date_params, max_results=DEFAULT_MAX_RESULTS,
                review_before_continue=review_before_continue,
            )
        except jobs.JobAlreadyRunning as exc:
            return _already_running(exc.job_id)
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
            # A cheap in-memory lookup (see jobs.active_job_id) -- lets the sidebar show
            # a "running" indicator for an entity the analyst isn't currently viewing,
            # including a job started from another browser tab/session.
            running_job_id = jobs.active_job_id(entry)
            entries.append({
                "slug": entry.name,
                "name": entity.name,
                "aliases": entity.aliases,
                "indicators": [prettify_indicator_name(i.name) for i in config.indicators],
                "last_searched_at": last_searched_at,
                "last_search_status": last_run["status"] if last_run else None,
                "run_count": len(runs),
                "datapoints_total": counts["datapoints_total"],
                "running": running_job_id is not None,
                "running_job_id": running_job_id,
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
            info_cache: dict = {}  # report headers, read once and shared across indicators
            for ind in config.indicators:
                rows = store.datapoints_with_review(entity=entity.name, indicator=ind.name)
                report = load_report_payload(store, entity.name, ind.name, info_cache)
                supported = sum(1 for r in rows if r["verification_status"] == "supported")
                flagged = sum(1 for r in rows if r["verification_status"] in ("overstated", "unsupported"))
                # Pipeline-side ledger, like supported/overstated above -- whether the
                # quote was actually found in the source text, independent of whether
                # an analyst has looked at it (see DESIGN.md's Two Ledgers Rule).
                grounded = sum(1 for r in rows if r["grounding_status"] in ("confirmed", "fuzzy_match"))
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
                    "grounded": grounded,
                    "reviewed": reviewed,
                    "report_state": report["state"],
                    "report_stale": report["stale"],
                    "report_confidence": report["confidence"],
                })

            sources: dict[str, dict] = {}
            for r in store.datapoints_with_review(entity=entity.name):
                key = r["filename"]
                if key not in sources:
                    sources[key] = {
                        "document_id": r["document_id"],
                        "filename": key,
                        **_report_info(r["filepath"], key),
                        "count": 0,
                        "reviewed": 0,
                        "flagged_unreviewed": 0,
                    }
                source = sources[key]
                source["count"] += 1
                if r["review_status"] != "unreviewed":
                    source["reviewed"] += 1
                elif r["verification_status"] in ("overstated", "unsupported"):
                    source["flagged_unreviewed"] += 1

            runs = store.list_search_runs(entity_name=entity.name)
            last_run = runs[0] if runs else None

        return jsonify({
            "group": entity.name,
            "aliases": entity.aliases,
            "stats": counts,
            "indicators": indicator_cards,
            "sources": sorted(
                sources.values(),
                key=lambda s: (
                    _report_priority({"total": s["count"], "reviewed": s["reviewed"], "flagged_unreviewed": s["flagged_unreviewed"]}),
                    s["document_id"],
                ),
            ),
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

    # --- indicator reports: the sourced roll-up shown on the Overview --------------------

    def _indicator_or_404(config, indicator: str):
        match = next((i for i in config.indicators if i.name == indicator), None)
        if match is None:
            abort(404, description=f"No indicator {indicator!r} in this project.")
        return match

    @app.get("/api/projects/<slug>/indicators/<indicator>/report")
    def api_indicator_report(slug, indicator):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        ind = _indicator_or_404(config, indicator)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            payload = load_report_payload(store, entity.name, ind.name)
        return jsonify({
            **payload,
            "indicator": {
                "slug": ind.name,
                "name": prettify_indicator_name(ind.name),
                "description": ind.description,
            },
        })

    @app.post("/api/projects/<slug>/indicators/<indicator>/report")
    def api_indicator_report_generate(slug, indicator):
        """Writes (or rewrites) the indicator's report in a background job -- one model call,
        preceded by dating any findings that predate event dates."""
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        ind = _indicator_or_404(config, indicator)
        entity = config.entities[0]
        with TriageStore(db_path) as store:
            has_findings = bool(store.datapoints_for(entity=entity.name, indicator=ind.name))
        if not has_findings:
            return jsonify({"error": "There are no findings for this indicator to write a report from."}), 400
        running = jobs.active_job_id(project_dir)
        if running:
            return _already_running(running)
        try:
            job_id = jobs.start_report_job(project_dir, ind.name)
        except jobs.JobAlreadyRunning as exc:
            return _already_running(exc.job_id)
        return jsonify({"job_id": job_id})

    # --- screening: what happened to every retrieved report ------------------------------

    def _screening_reason(mentions: list[dict]) -> str:
        """One line for the row: the model's reasoning about the entities it said were
        mentioned, or -- if it said none were -- whatever it said about the report."""
        chosen = [m for m in mentions if m["mentioned"]] or mentions
        seen: list[str] = []
        for m in chosen:
            if m["reason"] and m["reason"] not in seen:
                seen.append(m["reason"])
        return " ".join(seen)

    @app.get("/api/projects/<slug>/screening")
    def api_screening(slug):
        """Every stored report with what screening decided about it and why -- including
        the ones that never became findings, which nothing else in the UI shows."""
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        current_hash = config.config_hash()

        with TriageStore(db_path) as store:
            rows = store.screening_rows()
            mentions_by_doc = store.relevance_mentions_by_document()
            runs = store.list_search_runs(entity_name=config.entities[0].name)

        reports = []
        for r in rows:
            classified = screening.classify(r, current_hash)
            mentions = mentions_by_doc.get(r["document_id"], [])
            touched = list(dict.fromkeys(i for m in mentions for i in m["indicators_touched"]))
            reports.append({
                "document_id": r["document_id"],
                "filename": r["filename"],
                **_report_info(r["filepath"], r["filename"]),
                "origin": "search" if r["filename"].startswith("tavily-") else "upload",
                "outcome": classified["outcome"],
                "included_by_analyst": classified["included_by_analyst"],
                "stale": classified["stale"],
                "action": screening.allowed_action(classified["outcome"]),
                "reason": _screening_reason(mentions),
                "indicators_touched": touched,
                "finding_count": r["finding_count"],
                "finding_indicators": (r["finding_indicators"] or "").split(",") if r["finding_indicators"] else [],
                "verdict_source": r["verdict_source"],
                "model_version": r["model_version"],
                "judged_at": r["judged_at"],
                "prior_source": r["prior_source"],
                "overridden_at": r["overridden_at"],
                "mentions": mentions,
            })
        order = {outcome: i for i, outcome in enumerate(screening.OUTCOME_ORDER)}
        reports.sort(key=lambda rep: (order[rep["outcome"]], rep["document_id"]))

        return jsonify({
            "funnel": screening.funnel([rep["outcome"] for rep in reports]),
            "reports": reports,
            "indicators": [
                {"slug": i.name, "name": prettify_indicator_name(i.name), "description": i.description}
                for i in config.indicators
            ],
            "entities": [{"name": e.name, "aliases": e.aliases} for e in config.entities],
            "keyword_prefilter": config.keyword_prefilter,
            # Search-side numbers, summed over every search run. Results Tavily returned
            # with too little text to use are dropped before they're stored (only counted),
            # so they can't appear as rows -- this is the one place they're visible.
            "searches": {
                "runs": len(runs),
                "fetched": sum(r["fetched_count"] or 0 for r in runs),
                "discarded_too_short": sum(r["skipped_empty_count"] or 0 for r in runs),
            },
        })

    @app.post("/api/projects/<slug>/screening/recheck")
    def api_screening_recheck(slug):
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        body = request.get_json(force=True) or {}
        action = body.get("action")
        ids = body.get("document_ids")

        if action not in (screening.ASK_MODEL, screening.INCLUDE):
            return jsonify({"error": "action must be 'ask_model' or 'include'."}), 400
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            return jsonify({"error": "document_ids must be a non-empty list of report ids."}), 400
        ids = list(dict.fromkeys(ids))

        with TriageStore(db_path) as store:
            rows = {r["document_id"]: r for r in store.screening_rows()}
        unknown = [i for i in ids if i not in rows]
        if unknown:
            return jsonify({"error": f"Unknown report id(s): {unknown[:5]}."}), 400
        # Each action only makes sense for certain outcomes (see screening.ACTIONS_BY_OUTCOME):
        # re-asking the model about a report it already rejected would just repeat its
        # answer, and overriding a report that's already used or unreadable means nothing.
        wrong = [
            i for i in ids
            if screening.allowed_action(screening.classify(rows[i], config.config_hash())["outcome"]) != action
        ]
        if wrong:
            return jsonify({"error": f"'{action}' doesn't apply to report(s) {wrong[:5]} in their current state."}), 400

        running = jobs.active_job_id(project_dir)
        if running:
            return _already_running(running)
        try:
            job_id = jobs.start_recheck_job(project_dir, action, ids)
        except jobs.JobAlreadyRunning as exc:
            return _already_running(exc.job_id)
        return jsonify({"job_id": job_id})

    @app.get("/api/projects/<slug>/coverage")
    def api_coverage(slug):
        """Does the set of reports that became findings rest on a fair share of what was
        retrieved? Counts per screening outcome, plus the notes from triage.coverage about
        exclusions that look wrong (most reports skipped over a name variant, excluded reports
        that name the entity many times, reports with no verdict yet)."""
        project_dir = _project_dir(slug)
        config_path, _, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        current_hash = config.config_hash()

        with TriageStore(db_path) as store:
            rows = store.screening_rows()
            runs = store.list_search_runs(entity_name=entity.name)

        outcomes, excluded = [], []
        for r in rows:
            outcome = screening.classify(r, current_hash)["outcome"]
            outcomes.append(outcome)
            if outcome == screening.USED:
                continue
            try:
                text = Path(r["filepath"]).read_text(encoding="utf-8")
            except OSError:
                text = ""
            excluded.append({
                "document_id": r["document_id"],
                "title": _report_info(r["filepath"], r["filename"])["title"],
                "outcome": outcome,
                "text": text,
            })

        funnel = screening.funnel(outcomes)
        return jsonify({
            "funnel": funnel,
            "entity": {"name": entity.name, "aliases": entity.aliases},
            "searches": {
                "runs": len(runs),
                "fetched": sum(x["fetched_count"] or 0 for x in runs),
                "discarded_too_short": sum(x["skipped_empty_count"] or 0 for x in runs),
            },
            "notes": coverage.build_notes(entity.name, entity.aliases, funnel, excluded),
        })

    @app.post("/api/projects/<slug>/continue")
    def api_continue(slug):
        """Resumes a run paused for the analyst's relevance review (job status
        'awaiting_review'): extraction, verification, and summarization for whatever is
        currently judged relevant. Also safe to call with nothing pending -- every stage
        skips documents it has no new work for."""
        project_dir = _project_dir(slug)
        running = jobs.active_job_id(project_dir)
        if running:
            return _already_running(running)
        try:
            job_id = jobs.start_continue_job(project_dir)
        except jobs.JobAlreadyRunning as exc:
            return _already_running(exc.job_id)
        return jsonify({"job_id": job_id})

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

    def _finding_filters(slug: str) -> tuple[Path, dict]:
        """The db path and store filter kwargs shared by /findings and /findings/queue, so
        the table and the reader's queue can't drift on what a filter means."""
        config_path, _, db_path = project_paths(_project_dir(slug))
        entity = load_project_config(config_path).entities[0]
        return db_path, dict(
            entity=entity.name,
            indicator=request.args.get("indicator") or None,
            review_status=request.args.get("review") or None,
            verification_status=request.args.get("verification") or None,
            document_id=request.args.get("document_id", type=int),
        )

    @app.get("/api/projects/<slug>/findings")
    def api_findings(slug):
        db_path, filter_kwargs = _finding_filters(slug)
        sort = request.args.get("sort") or "default"
        page = max(1, request.args.get("page", 1, type=int))
        page_size = max(1, request.args.get("page_size", DEFAULT_PAGE_SIZE, type=int))

        with TriageStore(db_path) as store:
            total = store.count_datapoints_with_review(**filter_kwargs)
            rows = store.datapoints_with_review(
                **filter_kwargs, sort=sort, limit=page_size, offset=(page - 1) * page_size,
            )
            findings = [_finding_dict(r) for r in rows]

            # Per-report header info + progress for the reports on this page, so the
            # table can group rows under a report ("Title - 6 findings - 2 reviewed").
            # Progress covers the whole report, not just the rows a filter let through.
            progress = store.document_review_progress(list(dict.fromkeys(r["document_id"] for r in rows)))
            reports = {}
            for r in rows:
                if r["document_id"] not in reports:
                    reports[r["document_id"]] = {
                        **_report_info(r["filepath"], r["filename"]),
                        **progress.get(r["document_id"], {"total": 0, "reviewed": 0, "flagged_unreviewed": 0}),
                    }
        return jsonify({
            "findings": findings,
            "reports": reports,
            "page": page,
            "page_size": page_size,
            "total": total,
        })

    @app.get("/api/projects/<slug>/report-list")
    def api_report_list(slug):
        """The Findings tab's left pane: one entry per report that has at least one finding
        matching the filters (indicator / verification / review), with that report's whole-
        report review progress. `q` narrows to reports whose title, outlet, or any matching
        finding's assessment or quote contains the text. `finding_ids` are the matching
        findings in id order -- the order j/k steps through them."""
        db_path, filter_kwargs = _finding_filters(slug)
        filter_kwargs.pop("document_id", None)
        config = load_project_config(project_paths(_project_dir(slug))[0])
        indicator_order = {ind.name: i for i, ind in enumerate(config.indicators)}
        sort = request.args.get("sort") or "needs_review"
        if sort not in REPORT_LIST_SORTS:
            return jsonify({"error": f"sort must be one of {', '.join(REPORT_LIST_SORTS)}."}), 400
        query = (request.args.get("q") or "").strip().lower()

        with TriageStore(db_path) as store:
            rows = store.datapoints_with_review(**filter_kwargs, sort="default")
            grouped: dict[int, dict] = {}
            for r in rows:
                entry = grouped.get(r["document_id"])
                if entry is None:
                    entry = grouped[r["document_id"]] = {
                        "document_id": r["document_id"],
                        "filename": r["filename"],
                        **_report_info(r["filepath"], r["filename"]),
                        "finding_ids": [],
                        "matching_by_indicator": {},
                        "indicators": [],
                        "text": [],
                    }
                entry["finding_ids"].append(r["id"])
                entry["matching_by_indicator"].setdefault(r["indicator_name"], []).append(r["id"])
                label = prettify_indicator_name(r["indicator_name"])
                if label not in entry["indicators"]:
                    entry["indicators"].append(label)
                entry["text"].append(f"{r['assessment']} {r['evidence_quote']}".lower())
            progress = store.document_review_progress(list(grouped))
            # A report's findings grouped by indicator -- the unit the analyst decides on. Counted
            # over the whole report, whatever the filters matched (like `progress` above).
            group_stats: dict[int, dict[str, dict]] = {}
            for r in store.datapoints_with_review(entity=filter_kwargs["entity"], sort="default"):
                if r["document_id"] not in grouped:
                    continue
                g = group_stats.setdefault(r["document_id"], {}).setdefault(
                    r["indicator_name"], {"total": 0, "reviewed": 0, "flagged_unreviewed": 0})
                g["total"] += 1
                if r["review_status"] != "unreviewed":
                    g["reviewed"] += 1
                elif r["verification_status"] in ("overstated", "unsupported"):
                    g["flagged_unreviewed"] += 1

        reports = []
        for doc_id, e in grouped.items():
            haystack = " ".join([e["title"].lower(), e["outlet"].lower(), *e["text"]])
            if query and query not in haystack:
                continue
            prog = progress.get(doc_id, {"total": 0, "reviewed": 0, "flagged_unreviewed": 0})
            e.pop("text")
            by_indicator = e.pop("matching_by_indicator")
            stats = group_stats.get(doc_id, {})
            groups = [
                {
                    "slug": name,
                    "indicator": prettify_indicator_name(name),
                    "finding_ids": ids,  # the matching findings in this group
                    **stats.get(name, {"total": len(ids), "reviewed": 0, "flagged_unreviewed": 0}),
                }
                for name, ids in sorted(by_indicator.items(), key=lambda kv: indicator_order.get(kv[0], 999))
            ]
            reports.append({
                **e, **prog, "matching": len(e["finding_ids"]), "groups": groups,
                "group_total": len(stats), "group_reviewed": sum(1 for g in stats.values() if g["reviewed"] >= g["total"]),
            })

        if sort == "newest":
            reports.sort(key=lambda r: (-_published_timestamp(r["published"]), r["title"].lower()))
        elif sort == "outlet":
            reports.sort(key=lambda r: ((r["outlet"] or r["filename"]).lower(), r["title"].lower()))
        else:
            reports.sort(key=lambda r: (_report_priority(r), -_published_timestamp(r["published"]), r["title"].lower()))

        return jsonify({
            "reports": reports,
            "totals": {"reports": len(reports), "findings": sum(r["matching"] for r in reports)},
        })

    @app.get("/api/projects/<slug>/findings/queue")
    def api_findings_queue(slug):
        """Every matching finding as {id, document_id}, in `sort` order, unpaginated --
        the report reader's navigation list. Takes the same filters and sort as
        /findings, so a session walks exactly what the table shows, past page one."""
        db_path, filter_kwargs = _finding_filters(slug)
        sort = request.args.get("sort") or "default"
        with TriageStore(db_path) as store:
            rows = store.finding_queue(**filter_kwargs, sort=sort)
        return jsonify({"queue": [{"id": r["id"], "document_id": r["document_id"]} for r in rows]})

    @app.post("/api/projects/<slug>/findings/<int:datapoint_id>/review")
    def api_set_review(slug, datapoint_id):
        project_dir = _project_dir(slug)
        _, _, db_path = project_paths(project_dir)
        body = request.get_json(force=True) or {}
        status = body.get("status", "unreviewed")
        note = body.get("note")  # absent: leave the finding's note as it is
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
        note = body.get("note")  # absent: leave each finding's note as it is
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
            datapoints = store.datapoints_for_document(document_id) if row is not None else []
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
            # finding id -> [start, end) offsets of its quote in `body` (null if the quote
            # can't be located), found with the same normalization the grounding check uses.
            "spans": {
                str(d["id"]): (list(span) if (span := locate_quote(d["evidence_quote"], header["body"])) else None)
                for d in datapoints
            },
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
        running = jobs.active_job_id(project_dir)
        if running:
            return _already_running(running)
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

        try:
            job_id = jobs.start_process_job(project_dir)
        except jobs.JobAlreadyRunning as exc:
            return _already_running(exc.job_id)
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
