"""python -m triage <subcommand> -- see README for a full walkthrough."""

from __future__ import annotations

import argparse
import importlib.resources
import sys
from pathlib import Path

from triage.config import ProjectConfig, load_project_config
from triage.db.store import TriageStore
from triage.export.csv_export import export_all
from triage.ingestion.loader import load_reports
from triage.ingestion.tavily_search import (
    DEFAULT_MAX_RESULTS,
    TavilySearchError,
    resolve_date_params,
    search_entity_into_reports,
)
from triage.llm.client import get_client
from triage.pipeline.extraction import run_extraction_pass
from triage.pipeline.relevance import run_relevance_pass
from triage.pipeline.summarization import run_summarization_pass
from triage.pipeline.verification import run_verification_pass

PROJECT_CONFIG_FILENAME = "project.yaml"
DB_FILENAME = "triage.db"


def _project_paths(project_dir: str) -> tuple[Path, Path, Path]:
    root = Path(project_dir)
    return root / PROJECT_CONFIG_FILENAME, root / "reports", root / DB_FILENAME


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / "reports").mkdir(exist_ok=True)
    (root / "exports").mkdir(exist_ok=True)

    config_path = root / PROJECT_CONFIG_FILENAME
    if config_path.exists():
        print(f"{config_path} already exists -- not overwriting.")
    else:
        template = importlib.resources.files("triage.scaffold").joinpath("project_template.yaml").read_text(encoding="utf-8")
        config_path.write_text(template.format(project_name=args.name or root.name), encoding="utf-8")
        print(f"Wrote {config_path}")

    env_path = root / ".env"
    if not env_path.exists():
        env_path.write_text("ANTHROPIC_API_KEY=\n", encoding="utf-8")
        print(f"Wrote {env_path} -- fill in your API key before running.")

    print(f"Drop reports (.pdf/.txt/.md) into {root / 'reports'}, edit {config_path}, then run:")
    print(f"  python -m triage run --project {root}")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    config_path, reports_dir, db_path = _project_paths(args.project)
    config = load_project_config(config_path)
    with TriageStore(db_path) as store:
        store.init_db()
        docs = load_reports(reports_dir)
        for doc in docs:
            store.insert_document(doc)
        ok = sum(1 for d in docs if d.ingestion_status == "ok")
        empty = sum(1 for d in docs if d.ingestion_status == "empty_text")
        errors = sum(1 for d in docs if d.ingestion_status == "error")
        print(f"Ingested {len(docs)} file(s): {ok} ok, {empty} empty/unreadable, {errors} error.")
        for d in docs:
            if d.ingestion_status != "ok":
                print(f"  [{d.ingestion_status}] {d.filename}" + (f": {d.error_message}" if d.error_message else ""))
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    config_path, reports_dir, _db_path = _project_paths(args.project)
    config = load_project_config(config_path)

    try:
        date_params = resolve_date_params(
            time_range=args.time_range, start_date=args.start_date, end_date=args.end_date
        )
    except TavilySearchError as exc:
        print(f"ERROR: {exc}")
        return 1

    total_written = 0
    for entity in config.entities:
        try:
            summary = search_entity_into_reports(
                entity, reports_dir, max_results=args.max_results, date_params=date_params
            )
        except TavilySearchError as exc:
            print(f"  ERROR searching {entity.name!r}: {exc}")
            continue
        print(
            f"{entity.name}: fetched {summary.fetched}, wrote {summary.written} report(s), "
            f"skipped {summary.skipped_empty} (empty/too short)."
        )
        total_written += summary.written

    print(f"Wrote {total_written} report file(s) to {reports_dir}.")
    print(f"Run: python -m triage ingest --project {args.project}")
    return 0


def _print_progress(done: int, total: int) -> None:
    end = "\n" if done == total else ""
    print(f"\r  {done}/{total}", end=end, flush=True)


def cmd_relevance(args: argparse.Namespace) -> int:
    config_path, _reports_dir, db_path = _project_paths(args.project)
    config = load_project_config(config_path)
    client = get_client()
    with TriageStore(db_path) as store:
        summary = run_relevance_pass(
            config, store, client, limit=args.limit, force=args.force,
            max_concurrency=args.max_concurrency, progress=_print_progress,
        )
    print(f"Relevance: processed {summary.processed}, failed {summary.failed}.")
    for err in summary.errors:
        print(f"  ERROR: {err}")
    return 1 if summary.failed and not summary.processed else 0


def cmd_extract(args: argparse.Namespace) -> int:
    config_path, _reports_dir, db_path = _project_paths(args.project)
    config = load_project_config(config_path)
    client = get_client()
    with TriageStore(db_path) as store:
        summary = run_extraction_pass(
            config, store, client, limit=args.limit, force=args.force,
            max_concurrency=args.max_concurrency, progress=_print_progress,
        )
    print(f"Extraction: processed {summary.processed}, failed {summary.failed}.")
    for err in summary.errors:
        print(f"  ERROR: {err}")
    return 1 if summary.failed and not summary.processed else 0


def cmd_verify(args: argparse.Namespace) -> int:
    config_path, _reports_dir, db_path = _project_paths(args.project)
    config = load_project_config(config_path)
    client = get_client()
    with TriageStore(db_path) as store:
        summary = run_verification_pass(
            config, store, client, limit=args.limit, force=args.force,
            max_concurrency=args.max_concurrency, progress=_print_progress,
        )
    print(f"Verification: processed {summary.processed}, failed {summary.failed}.")
    for err in summary.errors:
        print(f"  ERROR: {err}")
    return 1 if summary.failed and not summary.processed else 0


def cmd_summarize(args: argparse.Namespace) -> int:
    config_path, _reports_dir, db_path = _project_paths(args.project)
    config = load_project_config(config_path)
    client = get_client()
    with TriageStore(db_path) as store:
        summary = run_summarization_pass(config, store, client, force=args.force)
    print(f"Summarization: processed {summary.processed}, failed {summary.failed}.")
    for err in summary.errors:
        print(f"  ERROR: {err}")
    return 1 if summary.failed and not summary.processed else 0


def cmd_run(args: argparse.Namespace) -> int:
    for step in (cmd_ingest, cmd_relevance, cmd_extract, cmd_verify, cmd_summarize):
        rc = step(args)
        if rc != 0:
            return rc
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    _config_path, _reports_dir, db_path = _project_paths(args.project)
    out_dir = Path(args.out) if args.out else Path(args.project) / "exports"
    with TriageStore(db_path) as store:
        counts = export_all(store, out_dir)
    for name, n in counts.items():
        print(f"Wrote {out_dir / name} ({n} row(s))")
    return 0


def cmd_webapp(args: argparse.Namespace) -> int:
    from triage.webapp.app import create_app

    app = create_app(Path(args.projects_dir).resolve())
    app.run(host="127.0.0.1", port=args.port, debug=False)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    _config_path, _reports_dir, db_path = _project_paths(args.project)
    with TriageStore(db_path) as store:
        counts = store.summary_counts()
    for key, value in counts.items():
        print(f"{key}: {value}")
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    from triage.eval.report import (
        collect_and_score,
        discover_project_dbs,
        render_csv,
        render_json,
        render_table,
    )

    if args.project:
        db_paths = [_project_paths(args.project)[2]]
    else:
        projects_dir = Path(args.all_projects)
        if not projects_dir.is_dir():
            print(f"{projects_dir} is not a directory.", file=sys.stderr)
            return 2
        db_paths = discover_project_dbs(projects_dir)
        if not db_paths:
            print(f"No projects (project.yaml + triage.db) found under {projects_dir}.", file=sys.stderr)
            return 2

    # Opening a missing SQLite path would silently create an empty database there and
    # then report "no labels" -- fail loudly on a mistyped path instead.
    missing = [p for p in db_paths if not p.exists()]
    if missing:
        print(f"No database at {missing[0]} -- check the --project path.", file=sys.stderr)
        return 2

    report = collect_and_score(db_paths)
    render = {"table": render_table, "json": render_json, "csv": render_csv}[args.format]
    print(render(report, len(db_paths)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m triage")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a new project directory")
    p_init.add_argument("dir")
    p_init.add_argument("--name", default=None)
    p_init.set_defaults(func=cmd_init)

    def add_project_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument("--project", required=True, help="Path to the project directory")

    def add_pass_args(p: argparse.ArgumentParser) -> None:
        add_project_arg(p)
        p.add_argument("--limit", type=int, default=None)
        p.add_argument("--force", action="store_true")
        p.add_argument(
            "--max-concurrency", type=int, default=None,
            help="Concurrent LLM calls in flight (default: project.yaml's model.max_concurrency, currently 8)",
        )

    p_ingest = sub.add_parser("ingest", help="Load reports/ into the datastore")
    add_project_arg(p_ingest)
    p_ingest.set_defaults(func=cmd_ingest)

    p_search = sub.add_parser("search", help="Fetch news via Tavily into reports/")
    add_project_arg(p_search)
    p_search.add_argument("--max-results", type=int, default=DEFAULT_MAX_RESULTS)
    p_search.add_argument("--time-range", choices=["day", "week", "month", "year", "all"], default=None)
    p_search.add_argument("--start-date", default=None, help="YYYY-MM-DD")
    p_search.add_argument("--end-date", default=None, help="YYYY-MM-DD")
    p_search.set_defaults(func=cmd_search)

    p_relevance = sub.add_parser("relevance", help="Run Pass 0 relevance triage")
    add_pass_args(p_relevance)
    p_relevance.set_defaults(func=cmd_relevance)

    p_extract = sub.add_parser("extract", help="Run Pass 1 indicator extraction")
    add_pass_args(p_extract)
    p_extract.set_defaults(func=cmd_extract)

    p_verify = sub.add_parser("verify", help="Run Pass 2 verification")
    add_pass_args(p_verify)
    p_verify.set_defaults(func=cmd_verify)

    p_summarize = sub.add_parser("summarize", help="Run Pass 3 indicator roll-up summaries")
    add_project_arg(p_summarize)
    p_summarize.add_argument("--force", action="store_true")
    p_summarize.set_defaults(func=cmd_summarize)

    p_run = sub.add_parser("run", help="ingest -> relevance -> extract -> verify -> summarize")
    add_pass_args(p_run)
    p_run.set_defaults(func=cmd_run)

    p_export = sub.add_parser("export", help="Write CSV exports")
    add_project_arg(p_export)
    p_export.add_argument("--out", default=None)
    p_export.set_defaults(func=cmd_export)

    p_status = sub.add_parser("status", help="Print progress counts")
    add_project_arg(p_status)
    p_status.set_defaults(func=cmd_status)

    p_score = sub.add_parser(
        "score", help="Score the pipeline's verdicts against your confirm/dismiss decisions"
    )
    target = p_score.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", help="Path to one project directory")
    target.add_argument(
        "--all-projects", metavar="DIR",
        help="Pool every project under DIR (e.g. the web app's --projects-dir)",
    )
    p_score.add_argument("--format", choices=["table", "json", "csv"], default="table")
    p_score.set_defaults(func=cmd_score)

    p_webapp = sub.add_parser("webapp", help="Run the analyst web UI")
    p_webapp.add_argument("--projects-dir", default="./web-projects", help="Root directory for auto-created projects")
    p_webapp.add_argument("--port", type=int, default=5000)
    p_webapp.set_defaults(func=cmd_webapp)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    return args.func(args)
