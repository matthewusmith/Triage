"""In-memory background job registry for the web app's search-and-run pipeline.

Local, single-analyst use only: jobs live in a process-wide dict tied to this
process's lifetime, run on daemon threads, and are polled by the frontend. A real
multi-user deployment would need a durable queue instead -- not needed here.
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path

from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.ingestion.loader import load_reports
from triage.ingestion.tavily_search import TavilySearchError, search_entity_into_reports
from triage.llm.client import get_client
from triage.pipeline.extraction import run_extraction_pass
from triage.pipeline.relevance import run_relevance_pass
from triage.pipeline.summarization import run_summarization_pass
from triage.pipeline.verification import run_verification_pass
from triage.webapp.projects import project_paths

_jobs: dict[str, dict] = {}
_lock = threading.Lock()

_STAGE_LABELS = {
    "relevance": "Checking relevance",
    "extracting": "Extracting findings",
    "verifying": "Verifying findings",
}


def _set(job_id: str, **fields) -> None:
    with _lock:
        _jobs[job_id].update(fields)


def get_job(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def _new_job() -> str:
    job_id = uuid.uuid4().hex
    with _lock:
        _jobs[job_id] = {
            "status": "running", "step": "starting", "message": "Starting...",
            "error": None, "progress": None,
        }
    return job_id


def start_search_job(project_dir: Path, date_params: dict, max_results: int) -> str:
    job_id = _new_job()
    thread = threading.Thread(
        target=_run_search_job, args=(job_id, project_dir, date_params, max_results), daemon=True
    )
    thread.start()
    return job_id


def start_process_job(project_dir: Path) -> str:
    """Runs ingest -> relevance -> extract -> verify -> summarize without a Tavily
    search first -- used after a manual file upload."""
    job_id = _new_job()
    thread = threading.Thread(target=_run_process, args=(job_id, project_dir), daemon=True)
    thread.start()
    return job_id


def _run_search_job(job_id: str, project_dir: Path, date_params: dict, max_results: int) -> None:
    try:
        config_path, reports_dir, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        indicator_names = [ind.name for ind in config.indicators]

        _set(job_id, step="searching", message="Searching press reporting...")
        with TriageStore(db_path) as store:
            for entity in config.entities:
                run_id = store.start_search_run(entity.name, date_params, indicator_names)
                try:
                    summary = search_entity_into_reports(
                        entity, reports_dir, max_results=max_results, date_params=date_params
                    )
                except TavilySearchError as exc:
                    store.fail_search_run(run_id, str(exc))
                    _set(job_id, status="error", error=str(exc), message=str(exc))
                    return
                store.complete_search_run(
                    run_id, fetched=summary.fetched, written=summary.written,
                    skipped_empty=summary.skipped_empty,
                )

        _run_process(job_id, project_dir, already_running=True)
    except Exception as exc:  # noqa: BLE001 -- surfaced to the UI, never dropped silently
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _run_process(job_id: str, project_dir: Path, already_running: bool = False) -> None:
    if not already_running:
        _new_job_reset(job_id)
    try:
        config_path, reports_dir, db_path = project_paths(project_dir)
        config = load_project_config(config_path)

        with TriageStore(db_path) as store:
            store.init_db()

            _set(job_id, step="ingesting", message="Reading reports...")
            for doc in load_reports(reports_dir):
                store.insert_document(doc)

            client = get_client()

            def _progress_callback(stage: str):
                def callback(done: int, total: int) -> None:
                    _set(
                        job_id,
                        message=f"{_STAGE_LABELS[stage]}... ({done}/{total})",
                        progress={"stage": stage, "done": done, "total": total},
                    )
                return callback

            _set(job_id, step="relevance", message="Checking relevance...", progress=None)
            run_relevance_pass(config, store, client, progress=_progress_callback("relevance"))

            _set(job_id, step="extracting", message="Extracting findings...", progress=None)
            run_extraction_pass(config, store, client, progress=_progress_callback("extracting"))

            _set(job_id, step="verifying", message="Verifying findings...", progress=None)
            run_verification_pass(config, store, client, progress=_progress_callback("verifying"))

            _set(job_id, step="summarizing", message="Summarizing by indicator...", progress=None)
            run_summarization_pass(config, store, client)

        _set(job_id, status="done", step="done", message="Done.")
    except Exception as exc:  # noqa: BLE001
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _new_job_reset(job_id: str) -> None:
    _set(job_id, status="running", step="starting", message="Starting...", error=None)
