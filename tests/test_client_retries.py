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
