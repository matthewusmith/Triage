import pytest

from tests.fake_anthropic import FakeClient
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.schema import ExtractionResult, extraction_result_parser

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
            "entity_name": "Group Alpha",
            "indicator_name": "financial_health",
            "assessment": "Lost funding.",
            "evidence_quote": "lost funding",
        }
    ]
}


def test_succeeds_on_first_try():
    client = FakeClient([{"tool": "record_datapoints", "input": VALID_INPUT}])
    result, usage = request_with_retries(
        client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
        tool=TOOL, parse=PARSE, label="test",
    )
    assert isinstance(result, ExtractionResult)
    assert len(result.datapoints) == 1
    assert len(client.calls) == 1


def test_retries_on_truncation_and_doubles_max_tokens():
    client = FakeClient([
        {"tool": "record_datapoints", "input": {}, "stop_reason": "max_tokens"},
        {"tool": "record_datapoints", "input": VALID_INPUT},
    ])
    result, _usage = request_with_retries(
        client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
        tool=TOOL, parse=PARSE, label="test", base_max_tokens=1000,
    )
    assert len(result.datapoints) == 1
    assert len(client.calls) == 2
    assert client.calls[0]["max_tokens"] == 1000
    assert client.calls[1]["max_tokens"] == 2000


def test_gives_up_after_truncation_retries_exhausted():
    client = FakeClient([
        {"tool": "record_datapoints", "input": {}, "stop_reason": "max_tokens"},
        {"tool": "record_datapoints", "input": {}, "stop_reason": "max_tokens"},
        {"tool": "record_datapoints", "input": {}, "stop_reason": "max_tokens"},
        {"tool": "record_datapoints", "input": {}, "stop_reason": "max_tokens"},
    ])
    with pytest.raises(LLMCallFailure, match="truncated"):
        request_with_retries(
            client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
            tool=TOOL, parse=PARSE, label="test", base_max_tokens=1000, max_truncation_retries=2,
        )


def test_retries_on_schema_validation_failure_and_self_corrects():
    bad_input = {"datapoints": [{"entity_name": "Unknown Entity", "indicator_name": "financial_health",
                                  "assessment": "x", "evidence_quote": "y"}]}
    client = FakeClient([
        {"tool": "record_datapoints", "input": bad_input},
        {"tool": "record_datapoints", "input": VALID_INPUT},
    ])
    result, _usage = request_with_retries(
        client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
        tool=TOOL, parse=PARSE, label="test",
    )
    assert len(result.datapoints) == 1
    assert len(client.calls) == 2
    # second call's messages include the error tool_result fed back to the model
    second_call_messages = client.calls[1]["messages"]
    user_blocks = [
        block
        for msg in second_call_messages
        if msg["role"] == "user" and isinstance(msg["content"], list)
        for block in msg["content"]
        if isinstance(block, dict)
    ]
    assert any(b.get("type") == "tool_result" and b.get("is_error") for b in user_blocks)


def test_gives_up_after_validation_retries_exhausted():
    bad_input = {"datapoints": [{"entity_name": "Unknown Entity", "indicator_name": "financial_health",
                                  "assessment": "x", "evidence_quote": "y"}]}
    client = FakeClient([{"tool": "record_datapoints", "input": bad_input}] * 4)
    with pytest.raises(LLMCallFailure, match="schema validation failed"):
        request_with_retries(
            client, model="claude-sonnet-5", system=SYSTEM, messages=[{"role": "user", "content": []}],
            tool=TOOL, parse=PARSE, label="test", max_validation_retries=3,
        )


# --- local-server context overflow ----------------------------------------------------

OVERFLOW_MESSAGE = (
    'Engine protocol predict request returned 400: {"error":{"code":400,"message":'
    '"request (9196 tokens) exceeds the available context size (8192 tokens), try increasing it"}}'
)


def _forbid_sleep(monkeypatch):
    def no_sleep(_seconds):
        raise AssertionError("backed off and retried a prompt that can never fit")

    monkeypatch.setattr("triage.llm.client.time.sleep", no_sleep)


def test_context_overflow_fails_fast_instead_of_retrying(monkeypatch):
    # LM Studio reports this as an HTTP 500, which the client otherwise treats as a
    # transient server error and retries with backoff. The same prompt is just as long
    # on every retry, so it must fail on the first call, with an actionable message.
    from tests.fake_anthropic import fake_server_error

    _forbid_sleep(monkeypatch)
    client = FakeClient([{"raises": fake_server_error(500, OVERFLOW_MESSAGE)}])

    with pytest.raises(LLMCallFailure, match="context length"):
        request_with_retries(
            client, model="local", system=SYSTEM, messages=[{"role": "user", "content": []}],
            tool=TOOL, parse=PARSE, label="test",
        )
    assert len(client.calls) == 1


def test_chat_reply_also_fails_fast_on_context_overflow(monkeypatch):
    from tests.fake_anthropic import fake_server_error
    from triage.llm.client import request_chat_reply

    _forbid_sleep(monkeypatch)
    client = FakeClient([{"raises": fake_server_error(500, OVERFLOW_MESSAGE)}])

    with pytest.raises(LLMCallFailure, match="context length"):
        request_chat_reply(client, model="local", system=SYSTEM, messages=[{"role": "user", "content": "hi"}], label="chat")
    assert len(client.calls) == 1


def test_validation_retry_answers_every_tool_use_block():
    """The model can emit the forced tool twice in one response. The retry must send a
    tool_result for BOTH blocks, or the API rejects it with a 400."""
    from types import SimpleNamespace

    usage = SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    bad = {"datapoints": [{"entity_name": "Nobody", "indicator_name": "financial_health", "assessment": "a", "evidence_quote": "q"}]}
    responses = [
        SimpleNamespace(stop_reason="tool_use", usage=usage, content=[
            SimpleNamespace(type="tool_use", id="toolu_a", name="record_datapoints", input=bad),
            SimpleNamespace(type="tool_use", id="toolu_b", name="record_datapoints", input=bad),
        ]),
        SimpleNamespace(stop_reason="tool_use", usage=usage, content=[
            SimpleNamespace(type="tool_use", id="toolu_c", name="record_datapoints", input=VALID_INPUT),
        ]),
    ]
    sent = []

    def create(**kwargs):
        sent.append(kwargs["messages"])
        return responses[len(sent) - 1]

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    request_with_retries(
        client, model="m", system=SYSTEM, messages=[{"role": "user", "content": []}],
        tool=TOOL, parse=PARSE, label="test",
    )
    results = sent[1][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["toolu_a", "toolu_b"]
    assert all(r["type"] == "tool_result" and r["is_error"] for r in results)
