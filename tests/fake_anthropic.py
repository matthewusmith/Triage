"""A stand-in for anthropic.Anthropic that replays scripted tool_use responses, so
pipeline orchestration can be exercised without network access or an API key.

Ported from STIX_Generator's tests/fake_anthropic.py (generic test infrastructure,
no domain-specific content).
"""

import copy
import threading
from types import SimpleNamespace

import httpx2
from anthropic import APIStatusError, RateLimitError


class FakeClient:
    def __init__(self, scripted: list[dict], *, match_by_content: bool = False):
        """scripted: list of dicts, one per API call. Keys:
        tool (str), input (dict), stop_reason (default 'end_turn') for a forced-tool
        call. A step with a "text" key (str) instead of tool/input scripts a plain-text
        reply (no tool_choice in the request) -- used for triage.llm.client's
        request_chat_reply. A step with a "raises" key (an exception instance) raises
        that instead of returning a response -- used to script rate-limit/transient-
        error retries.

        By default steps are matched positionally (script[0] answers the first call
        received, etc.), which only makes sense when calls arrive in a known order.
        A pipeline pass run with max_concurrency > 1 doesn't guarantee which
        document's call arrives first -- pass match_by_content=True and give each
        step a "match" callable (kwargs -> bool) to pick a step by request content
        instead of arrival order.
        """
        self._scripted = list(scripted)
        self._match_by_content = match_by_content
        self._lock = threading.Lock()
        self.calls: list[dict] = []
        self.messages = SimpleNamespace(create=self._create)

    def _pop_step(self, kwargs: dict) -> dict:
        if not self._match_by_content:
            return self._scripted.pop(0)
        for i, candidate in enumerate(self._scripted):
            matcher = candidate.get("match")
            if matcher and matcher(kwargs):
                return self._scripted.pop(i)
        raise AssertionError(f"no scripted step matched call content: {kwargs}")

    def _create(self, **kwargs):
        with self._lock:
            self.calls.append(copy.deepcopy(kwargs))
            call_number = len(self.calls)
            if not self._scripted:
                raise AssertionError(f"unexpected API call #{call_number}: tool_choice={kwargs.get('tool_choice')}")
            step = self._pop_step(kwargs)

        if "raises" in step:
            raise step["raises"]

        usage = SimpleNamespace(
            input_tokens=100,
            output_tokens=50,
            cache_read_input_tokens=step.get("cached", 0),
            cache_creation_input_tokens=step.get("cache_created", 0),
        )

        if "text" in step:
            block = SimpleNamespace(type="text", text=step["text"])
            return SimpleNamespace(content=[block], stop_reason=step.get("stop_reason", "end_turn"), usage=usage)

        expected = kwargs["tool_choice"]["name"]
        assert step["tool"] == expected, f"call #{call_number} expected tool {expected}, script had {step['tool']}"
        block = SimpleNamespace(type="tool_use", id=f"toolu_{call_number}", name=step["tool"], input=step["input"])
        return SimpleNamespace(content=[block], stop_reason=step.get("stop_reason", "end_turn"), usage=usage)


def fake_rate_limit_error(retry_after: str | None = None) -> RateLimitError:
    """Builds a real RateLimitError (429), for scripting a FakeClient step's
    "raises" key in a retry test."""
    return _fake_api_status_error(RateLimitError, 429, retry_after=retry_after)


def fake_server_error(status_code: int = 503, message: str = "fake error") -> APIStatusError:
    """Builds a real transient-server-error APIStatusError (5xx), for scripting a
    FakeClient step's "raises" key in a retry test. message lets a test mimic a
    specific server's error text (e.g. a local server's context-overflow 500)."""
    return _fake_api_status_error(APIStatusError, status_code, message=message)


def _fake_api_status_error(error_cls, status_code: int, *, retry_after: str | None = None, message: str = "fake error"):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    body = {"error": {"type": "error", "message": message}}
    response = httpx2.Response(status_code, headers=headers, request=request, json=body)
    return error_cls(message, response=response, body=body)
