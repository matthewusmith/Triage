"""In-memory background job registry for the web app's search-and-run pipeline.

Local, single-analyst use only: jobs live in a process-wide dict tied to this
process's lifetime, run on daemon threads, and are polled by the frontend. A real
multi-user deployment would need a durable queue instead -- not needed here.
"""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

from triage import screening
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
_active: dict[str, str] = {}  # resolved project dir -> id of its one running job
_lock = threading.Lock()

# Finished jobs are only kept long enough for the frontend's poller (and a stray late
# request) to read their final state; without a cap a long-lived process accumulates
# every job it has ever run.
_FINISHED_JOB_TTL_SECONDS = 3600

_STAGE_LABELS = {
    "relevance": "Checking relevance",
    "extracting": "Extracting findings",
    "verifying": "Verifying findings",
}


class JobAlreadyRunning(RuntimeError):
    """A job for this project is already in flight. Two pipelines against one
    triage.db would interleave writes and re-process the same documents, and a search
    rewrites project.yaml under the running one."""

    def __init__(self, job_id: str):
        super().__init__(f"A run for this project is already in progress (job {job_id}).")
        self.job_id = job_id


def _project_key(project_dir: Path) -> str:
    return str(Path(project_dir).resolve())


def _set(job_id: str, **fields) -> None:
    with _lock:
        _jobs[job_id].update(fields)


def get_job(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def active_job_id(project_dir: Path) -> str | None:
    """The id of the project's running job, or None. Routes use this to refuse early,
    before they touch the project's files -- start_*_job's own check is what actually
    closes the race between two near-simultaneous requests."""
    with _lock:
        return _active.get(_project_key(project_dir))


def _new_job(project_dir: Path) -> str:
    key = _project_key(project_dir)
    with _lock:
        existing = _active.get(key)
        if existing is not None:
            raise JobAlreadyRunning(existing)

        cutoff = time.time() - _FINISHED_JOB_TTL_SECONDS
        for stale_id in [
            jid for jid, job in _jobs.items()
            if job.get("finished_at") is not None and job["finished_at"] < cutoff
        ]:
            del _jobs[stale_id]

        job_id = uuid.uuid4().hex
        _jobs[job_id] = {
            "status": "running", "step": "starting", "message": "Starting...",
            "error": None, "progress": None, "failures": [], "finished_at": None,
        }
        _active[key] = job_id
    return job_id


def _finish(project_dir: Path, job_id: str) -> None:
    with _lock:
        _jobs[job_id]["finished_at"] = time.time()
        key = _project_key(project_dir)
        if _active.get(key) == job_id:
            del _active[key]


def _run_guarded(job_id: str, project_dir: Path, fn, *args) -> None:
    """Thread target: runs fn, then always frees the project's job slot -- including
    when fn ends in an error status -- so one failed run can't lock the project out."""
    try:
        fn(job_id, project_dir, *args)
    finally:
        _finish(project_dir, job_id)


def start_search_job(project_dir: Path, date_params: dict, max_results: int) -> str:
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded,
        args=(job_id, project_dir, _run_search_job, date_params, max_results),
        daemon=True,
    )
    thread.start()
    return job_id


def start_process_job(project_dir: Path) -> str:
    """Runs ingest -> relevance -> extract -> verify -> summarize without a Tavily
    search first -- used after a manual file upload."""
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded, args=(job_id, project_dir, _run_process), daemon=True
    )
    thread.start()
    return job_id


def start_recheck_job(project_dir: Path, action: str, document_ids: list[int]) -> str:
    """Screening tab re-check: `action` is screening.ASK_MODEL (run relevance on exactly
    these reports) or screening.INCLUDE (override a "not relevant" verdict), followed by
    extraction / verification / summaries for whatever that unlocked."""
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded, args=(job_id, project_dir, _run_recheck, action, document_ids), daemon=True
    )
    thread.start()
    return job_id


def _run_recheck(job_id: str, project_dir: Path, action: str, document_ids: list[int]) -> None:
    _run_process(job_id, project_dir, already_running=True, recheck=(action, document_ids))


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


def _run_process(
    job_id: str, project_dir: Path, already_running: bool = False,
    recheck: tuple[str, list[int]] | None = None,
) -> None:
    """recheck: (action, document_ids) from the Screening tab. Only the relevance step
    differs -- everything downstream (extraction, verification, summaries, and the
    failure reporting) is the normal pipeline, which picks up whatever now needs work."""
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

            # A pass swallows per-document LLMCallFailures (so one bad document doesn't
            # abort the run) and reports them only through its RunSummary. Recording
            # them here is what keeps a partly-failed run from ending at a plain "Done."
            # -- a silently incomplete result set would look identical to a complete one.
            failures: list[dict] = []

            def _record(stage: str, summary) -> None:
                failures.extend({"stage": stage, "error": err} for err in summary.errors)
                _set(job_id, failures=list(failures))

            if recheck and recheck[0] == screening.INCLUDE:
                # The analyst's call replaces the model's "not relevant": record it and go
                # straight to extraction -- there's nothing to re-ask.
                _set(job_id, step="relevance", message="Including the selected reports...", progress=None)
                store.override_relevance(recheck[1])
            elif recheck:
                _set(job_id, step="relevance", message="Asking the model about the selected reports...", progress=None)
                _record("relevance", run_relevance_pass(
                    config, store, client, document_ids=recheck[1], progress=_progress_callback("relevance")))
            else:
                _set(job_id, step="relevance", message="Checking relevance...", progress=None)
                _record("relevance", run_relevance_pass(
                    config, store, client, progress=_progress_callback("relevance")))

            _set(job_id, step="extracting", message="Extracting findings...", progress=None)
            _record("extracting", run_extraction_pass(
                config, store, client, progress=_progress_callback("extracting")))

            _set(job_id, step="verifying", message="Verifying findings...", progress=None)
            _record("verifying", run_verification_pass(
                config, store, client, progress=_progress_callback("verifying")))

            _set(job_id, step="summarizing", message="Summarizing by indicator...", progress=None)
            _record("summarizing", run_summarization_pass(config, store, client))

        if failures:
            noun = "item" if len(failures) == 1 else "items"
            message = f"Done, but {len(failures)} {noun} couldn't be processed."
        else:
            message = "Done."
        _set(job_id, status="done", step="done", message=message)
    except Exception as exc:  # noqa: BLE001
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _new_job_reset(job_id: str) -> None:
    _set(job_id, status="running", step="starting", message="Starting...", error=None)
