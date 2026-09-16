"""Covers the two behaviors introduced by parallelizing the pipeline passes: that a
concurrent run still processes every document regardless of thread-scheduling order,
and that request_with_retries backs off (with jitter) on rate-limit/transient errors
instead of propagating them as an unhandled exception."""

from pathlib import Path

from tests.fake_anthropic import FakeClient, fake_rate_limit_error, fake_server_error
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.ingestion.loader import load_reports
from triage.llm.client import request_with_retries
from triage.llm.prompts import RELEVANCE_TOOL_NAME
from triage.pipeline.relevance import run_relevance_pass
from triage.schema import extraction_result_parser

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"

SYSTEM = [{"type": "text", "text": "system prompt", "cache_control": {"type": "ephemeral"}}]
TOOL = {
    "name": "record_datapoints",
    "description": "d",
    "input_schema": {"type": "object", "properties": {"datapoints": {"type": "array"}}},
}
PARSE = extraction_result_parser(["Group Alpha"], ["financial_health"])
VALID_INPUT = {
    "datapoints": [
        {
            "entity_name": "Group Alpha", "indicator_name": "financial_health",
            "assessment": "Lost funding.", "evidence_quote": "lost funding",
        }
    ]
}


def _matches_document(filename: str):
    def matcher(kwargs: dict) -> bool:
        for msg in kwargs.get("messages", []):
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if isinstance(block, dict) and filename in block.get("text", ""):
                    return True
        return False

    return matcher


def test_relevance_pass_processes_all_documents_under_concurrency(tmp_path):
    """Runs two documents through a real thread pool (max_concurrency=4). A real pool
    doesn't guarantee which document's call arrives first, so the script is matched by
    request content (the document filename embedded in the user message) rather than
    by position -- proving the pass is correct regardless of completion order."""
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    for doc in load_reports(FIXTURE_ROOT / "reports"):
        store.insert_document(doc)

    # irrelevant_doc.txt mentions neither tracked entity, so the pre-filter scan
    # fast-paths it -- only these two documents make a scripted LLM call.
    scripted = [
        {
            "tool": RELEVANCE_TOOL_NAME,
            "match": _matches_document("mixed_findings_doc.txt"),
            "input": {
                "document_relevant": True,
                "entities": [
                    {"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "n/a"},
                    {"entity_name": "Group Beta", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "finances discussed"},
                ],
            },
        },
        {
            "tool": RELEVANCE_TOOL_NAME,
            "match": _matches_document("relevant_doc.txt"),
            "input": {
                "document_relevant": True,
                "entities": [
                    {"entity_name": "Group Alpha", "mentioned": True, "indicators_touched": ["financial_health", "leadership"], "reason": "funding and leadership discussed"},
                    {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "n/a"},
                ],
            },
        },
    ]
    client = FakeClient(scripted, match_by_content=True)

    progress_calls: list[tuple[int, int]] = []
    summary = run_relevance_pass(
        config, store, client, max_concurrency=4,
        progress=lambda done, total: progress_calls.append((done, total)),
    )

    assert summary.processed == 3  # 2 real LLM calls + 1 fast-pathed
    assert summary.failed == 0
    assert len(client.calls) == 2
    assert progress_calls[-1] == (3, 3)
    assert {t[1] for t in progress_calls} == {3}  # total is stable across every tick

    counts = store.summary_counts()
    assert counts["relevance_done"] == 3
    assert counts["relevant_documents"] == 2
    assert counts["relevance_fastpathed"] == 1

    store.close()


def test_request_with_retries_backs_off_on_rate_limit_then_succeeds(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("triage.llm.client.time.sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr("triage.llm.client.random.uniform", lambda a, b: 0)

    client = FakeClient([
        {"raises": fake_rate_limit_error(retry_after="1")},
        {"raises": fake_server_error(503)},
        {"tool": "record_datapoints", "input": VALID_INPUT},
    ])

    result, _usage = request_with_retries(
        client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
        tool=TOOL, parse=PARSE, label="test",
    )

    assert len(result.datapoints) == 1
    assert len(client.calls) == 3
    # First error carries Retry-After: 1 -> waits 1s; second has none -> falls back
    # to exponential backoff (2 ** attempt 2 = 4s). Jitter is patched to 0 above.
    assert sleeps == [1.0, 4.0]


def test_request_with_retries_gives_up_after_rate_limit_retries_exhausted(monkeypatch):
    monkeypatch.setattr("triage.llm.client.time.sleep", lambda seconds: None)
    monkeypatch.setattr("triage.llm.client.random.uniform", lambda a, b: 0)

    client = FakeClient([{"raises": fake_rate_limit_error()}] * 6)

    import pytest
    from triage.llm.client import LLMCallFailure

    with pytest.raises(LLMCallFailure, match="rate-limited"):
        request_with_retries(
            client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
            tool=TOOL, parse=PARSE, label="test", max_rate_limit_retries=5,
        )


def test_request_with_retries_does_not_retry_non_retryable_status_errors():
    """A 400-class error (other than 429) is the request's own fault -- retrying it
    would just fail the same way again, so it should propagate immediately."""
    client = FakeClient([{"raises": _bad_request_error()}])

    import pytest
    from anthropic import APIStatusError

    with pytest.raises(APIStatusError):
        request_with_retries(
            client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
            tool=TOOL, parse=PARSE, label="test",
        )
    assert len(client.calls) == 1


def _bad_request_error():
    import httpx2
    from anthropic import BadRequestError

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"error": {"type": "invalid_request_error", "message": "bad request"}}
    response = httpx2.Response(400, request=request, json=body)
    return BadRequestError("bad request", response=response, body=body)
