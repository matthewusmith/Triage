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
from triage.pipeline.dating import run_dating_pass
from triage.pipeline.extraction import run_extraction_pass
from triage.pipeline.relevance import run_relevance_pass
from triage.pipeline.reports import generate_indicator_report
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
    "dating": "Dating findings",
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


def start_search_job(
    project_dir: Path, date_params: dict, max_results: int, review_before_continue: bool = True,
) -> str:
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded,
        args=(job_id, project_dir, _run_search_job, date_params, max_results, review_before_continue),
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


def start_continue_job(project_dir: Path) -> str:
    """Resumes a run paused for the analyst's relevance review (see
    _run_process's stop_after_relevance): extraction -> verification -> summarization
    only, since relevance already ran. Also fine to call with nothing actually pending
    -- every stage skips documents it has no new work for."""
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded, args=(job_id, project_dir, _run_continue), daemon=True
    )
    thread.start()
    return job_id


def start_recheck_job(project_dir: Path, action: str, document_ids: list[int]) -> str:
    """"Ask the model" / "Include anyway" re-check: `action` is screening.ASK_MODEL (run relevance on exactly
    these reports) or screening.INCLUDE (override a "not relevant" verdict), followed by
    extraction / verification / summaries for whatever that unlocked."""
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded, args=(job_id, project_dir, _run_recheck, action, document_ids), daemon=True
    )
    thread.start()
    return job_id


def start_report_job(project_dir: Path, indicator_name: str) -> str:
    """Writes one indicator's sourced report (see triage.pipeline.reports). Findings that
    predate event dates are dated first, so the report's timeline has them."""
    job_id = _new_job(project_dir)
    thread = threading.Thread(
        target=_run_guarded, args=(job_id, project_dir, _run_report, indicator_name), daemon=True
    )
    thread.start()
    return job_id


def _run_report(job_id: str, project_dir: Path, indicator_name: str) -> None:
    try:
        config_path, _reports_dir, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        entity = config.entities[0]
        label = indicator_name.replace("_", " ")
        with TriageStore(db_path) as store:
            client = get_client()
            failures, record = _make_recorder(job_id)

            _set(job_id, step="dating", message="Dating findings...", progress=None)
            record("dating", run_dating_pass(config, store, client, progress=_progress_callback(job_id, "dating")))

            _set(job_id, step="reporting", message=f"Writing the {label} report...", progress=None)
            generate_indicator_report(config, store, client, entity.name, indicator_name)
        _set(job_id, status="done", step="done", message=_finish_message(failures))
    except Exception as exc:  # noqa: BLE001 -- surfaced to the UI, never dropped silently
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _run_recheck(job_id: str, project_dir: Path, action: str, document_ids: list[int]) -> None:
    _run_process(job_id, project_dir, already_running=True, recheck=(action, document_ids))


def _run_search_job(
    job_id: str, project_dir: Path, date_params: dict, max_results: int,
    review_before_continue: bool,
) -> None:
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

        _run_process(job_id, project_dir, already_running=True, stop_after_relevance=review_before_continue)
    except Exception as exc:  # noqa: BLE001 -- surfaced to the UI, never dropped silently
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _progress_callback(job_id: str, stage: str):
    def callback(done: int, total: int) -> None:
        _set(
            job_id,
            message=f"{_STAGE_LABELS[stage]}... ({done}/{total})",
            progress={"stage": stage, "done": done, "total": total},
        )
    return callback


def _make_recorder(job_id: str):
    # A pass swallows per-document LLMCallFailures (so one bad document doesn't abort
    # the run) and reports them only through its RunSummary. Recording them here is
    # what keeps a partly-failed run from ending at a plain "Done." -- a silently
    # incomplete result set would look identical to a complete one.
    failures: list[dict] = []

    def _record(stage: str, summary) -> None:
        failures.extend({"stage": stage, "error": err} for err in summary.errors)
        _set(job_id, failures=list(failures))

    return failures, _record


def _finish_message(failures: list[dict]) -> str:
    if not failures:
        return "Done."
    noun = "item" if len(failures) == 1 else "items"
    return f"Done, but {len(failures)} {noun} couldn't be processed."


def _run_downstream(job_id: str, config, store: TriageStore, client, failures: list[dict], record) -> None:
    """Extraction -> verification -> summarization: the part of the pipeline that only
    ever runs once relevance verdicts already exist. Shared by a run that goes straight
    through and by start_continue_job, which resumes exactly here after the analyst's
    relevance review."""
    _set(job_id, step="extracting", message="Extracting findings...", progress=None)
    record("extracting", run_extraction_pass(
        config, store, client, progress=_progress_callback(job_id, "extracting")))

    _set(job_id, step="verifying", message="Verifying findings...", progress=None)
    record("verifying", run_verification_pass(
        config, store, client, progress=_progress_callback(job_id, "verifying")))

    # A no-op for findings extracted with an event_date; only dates ones that predate it.
    _set(job_id, step="dating", message="Dating findings...", progress=None)
    record("dating", run_dating_pass(config, store, client, progress=_progress_callback(job_id, "dating")))

    _set(job_id, step="summarizing", message="Summarizing by indicator...", progress=None)
    record("summarizing", run_summarization_pass(config, store, client))


def _run_process(
    job_id: str, project_dir: Path, already_running: bool = False,
    recheck: tuple[str, list[int]] | None = None,
    stop_after_relevance: bool = False,
) -> None:
    """recheck: (action, document_ids) from "Ask the model" / "Include anyway". Only the relevance step
    differs -- everything downstream (extraction, verification, summaries, and the
    failure reporting) is the normal pipeline, which picks up whatever now needs work.

    stop_after_relevance: pause after relevance verdicts are in, before any extraction
    or verification call is made, so the analyst can review what the model judged
    relevant before spending the more expensive downstream calls on it. Only ever set
    on the initial search-triggered run -- never on a recheck, which is itself the
    analyst already acting on that review, so it always runs on through to done."""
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
            failures, record = _make_recorder(job_id)

            if recheck and recheck[0] == screening.INCLUDE:
                # The analyst's call replaces the model's "not relevant": record it and go
                # straight to extraction -- there's nothing to re-ask.
                _set(job_id, step="relevance", message="Including the selected reports...", progress=None)
                store.override_relevance(recheck[1])
            elif recheck:
                _set(job_id, step="relevance", message="Asking the model about the selected reports...", progress=None)
                record("relevance", run_relevance_pass(
                    config, store, client, document_ids=recheck[1], progress=_progress_callback(job_id, "relevance")))
            else:
                _set(job_id, step="relevance", message="Checking relevance...", progress=None)
                record("relevance", run_relevance_pass(
                    config, store, client, progress=_progress_callback(job_id, "relevance")))

            if stop_after_relevance and not recheck:
                # Freeing this project's job slot happens automatically once this function
                # returns (_run_guarded's `finally` always calls _finish) -- so a screening
                # recheck or the eventual "Continue" can start its own job right away.
                _set(
                    job_id, status="awaiting_review", step="awaiting_review",
                    message="Relevance check complete -- review before continuing.", progress=None,
                )
                return

            _run_downstream(job_id, config, store, client, failures, record)

        _set(job_id, status="done", step="done", message=_finish_message(failures))
    except Exception as exc:  # noqa: BLE001
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _run_continue(job_id: str, project_dir: Path) -> None:
    """Resumes a run paused by stop_after_relevance: extraction -> verification ->
    summarization only, since relevance already ran."""
    _new_job_reset(job_id)
    try:
        config_path, _reports_dir, db_path = project_paths(project_dir)
        config = load_project_config(config_path)
        with TriageStore(db_path) as store:
            client = get_client()
            failures, record = _make_recorder(job_id)
            _run_downstream(job_id, config, store, client, failures, record)
        _set(job_id, status="done", step="done", message=_finish_message(failures))
    except Exception as exc:  # noqa: BLE001
        _set(job_id, status="error", error=str(exc), message=str(exc))


def _new_job_reset(job_id: str) -> None:
    _set(job_id, status="running", step="starting", message="Starting...", error=None)
