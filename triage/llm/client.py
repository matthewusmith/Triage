"""Anthropic SDK wrapper: forced tool-use with retry-on-truncation and
retry-on-schema-validation-failure. Ported pattern from STIX_Generator's
extraction/extractor.py `_request()`.

Cache placement differs from STIX on purpose (see the project plan): STIX puts the
cache breakpoint on the report text (constant across its 3 passes on one document).
Triage's report text is different on every call, but the taxonomy-driven system prompt
is constant across every document in a pipeline run -- so callers here put
`cache_control` on the last block of `system` instead, and pass the per-document report
text as an uncached message block.
"""

from __future__ import annotations

import os
import random
import time
from typing import Callable, TypeVar

from anthropic import Anthropic, APIStatusError, RateLimitError
from pydantic import BaseModel, ValidationError

from triage.env import load_env

MAX_TOKENS_CEILING = 32000
DEFAULT_MAX_TRUNCATION_RETRIES = 2
DEFAULT_MAX_VALIDATION_RETRIES = 3
DEFAULT_MAX_RATE_LIMIT_RETRIES = 5

T = TypeVar("T", bound=BaseModel)


class LLMCallFailure(RuntimeError):
    """Raised when a stage's LLM call can't be completed after retries. Callers catch
    this per-document so one bad document doesn't abort an entire run."""


def get_client() -> Anthropic:
    """The Anthropic SDK reads ANTHROPIC_API_KEY and ANTHROPIC_BASE_URL itself, which is
    how Triage can be pointed at any Anthropic-compatible server (a corporate gateway,
    or a local model server) with no code change -- see .env.example."""
    load_env()
    return Anthropic()


def _is_context_overflow(exc: APIStatusError) -> bool:
    """Local servers (LM Studio / llama.cpp) report a prompt that doesn't fit the loaded
    context window as an HTTP 500, which this module otherwise treats as a transient
    server error. Retrying can never help -- the same prompt is just as long the next
    time -- so callers fail fast on it instead of backing off for a minute first."""
    return "exceeds the available context size" in str(exc)


def _retry_after_seconds(exc: APIStatusError) -> float | None:
    value = exc.response.headers.get("retry-after")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def request_with_retries(
    client: Anthropic,
    *,
    model: str,
    system: list[dict],
    messages: list[dict],
    tool: dict,
    parse: Callable[[dict], T],
    label: str,
    base_max_tokens: int = 4096,
    max_truncation_retries: int = DEFAULT_MAX_TRUNCATION_RETRIES,
    max_validation_retries: int = DEFAULT_MAX_VALIDATION_RETRIES,
    max_rate_limit_retries: int = DEFAULT_MAX_RATE_LIMIT_RETRIES,
):
    """Calls messages.create with a single forced tool, retrying on truncation
    (doubling max_tokens), on schema-validation failure (feeding the error back as
    an error tool_result so the model self-corrects), and on rate-limit/transient
    server errors (exponential backoff with jitter, honoring Retry-After when the API
    sends one). Returns (parsed_model, usage).

    The rate-limit backoff matters once callers run this concurrently (see
    triage.pipeline.concurrency): several pool threads can get rate-limited by the
    same burst, and jittering each one's wait keeps them from retrying in lockstep and
    re-triggering the limit. A plain time.sleep() here only blocks the one worker
    thread that hit the limit, not the whole process.

    Raises LLMCallFailure if retries are exhausted.
    """
    current_max_tokens = base_max_tokens
    truncation_attempts = 0
    validation_attempts = 0
    rate_limit_attempts = 0
    local_messages = list(messages)

    while True:
        try:
            response = client.messages.create(
                model=model,
                max_tokens=current_max_tokens,
                system=system,
                tools=[tool],
                tool_choice={"type": "tool", "name": tool["name"]},
                messages=local_messages,
            )
        except APIStatusError as exc:
            # RateLimitError (429) is a subclass of APIStatusError; also retry 5xx
            # (transient server-side errors), but not other 4xx (those won't succeed
            # on retry -- a bad request stays bad).
            if not isinstance(exc, RateLimitError) and exc.status_code < 500:
                raise
            if _is_context_overflow(exc):
                raise LLMCallFailure(
                    f"{label}: the text is longer than the model's loaded context window. "
                    "Load the model with a larger context length, or use one with a bigger context window."
                ) from exc
            rate_limit_attempts += 1
            if rate_limit_attempts > max_rate_limit_retries:
                raise LLMCallFailure(
                    f"{label}: rate-limited/server error after {rate_limit_attempts} attempt(s): {exc}"
                ) from exc
            wait = _retry_after_seconds(exc)
            if wait is None:
                wait = 2 ** rate_limit_attempts
            time.sleep(wait + random.uniform(0, 1))
            continue

        tool_use_blocks = [block for block in response.content if block.type == "tool_use"]
        if not tool_use_blocks:
            raise LLMCallFailure(
                f"{label}: model did not call {tool['name']!r}; stop_reason={response.stop_reason}"
            )
        tool_use = tool_use_blocks[0]

        # A truncated tool call can still be syntactically valid JSON (a trailing array
        # just never gets written and falls back to its default), so stop_reason is
        # checked before validation -- a passing schema check proves nothing about
        # completeness.
        if response.stop_reason == "max_tokens":
            truncation_attempts += 1
            if truncation_attempts > max_truncation_retries or current_max_tokens >= MAX_TOKENS_CEILING:
                raise LLMCallFailure(
                    f"{label}: truncated at {current_max_tokens} output tokens on every attempt."
                )
            current_max_tokens = min(current_max_tokens * 2, MAX_TOKENS_CEILING)
            continue

        try:
            parsed = parse(tool_use.input)
        except (ValidationError, ValueError) as exc:
            validation_attempts += 1
            if validation_attempts > max_validation_retries:
                raise LLMCallFailure(
                    f"{label}: schema validation failed after {validation_attempts} attempt(s): {exc}"
                ) from exc
            local_messages = [
                *local_messages,
                {"role": "assistant", "content": response.content},
                {
                    "role": "user",
                    # Every tool_use block in the assistant turn needs a result, or the API
                    # rejects the retry with a 400 -- and the model can emit the forced tool
                    # more than once in a single response. The first is the one we parsed.
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": (
                                f"Your input did not match the required schema:\n{exc}\n"
                                f"Call {tool['name']} again with corrected input."
                                if block is tool_use
                                else f"Ignored: call {tool['name']} exactly once."
                            ),
                            "is_error": True,
                        }
                        for block in tool_use_blocks
                    ],
                },
            ]
            continue

        return parsed, response.usage


def request_chat_reply(
    client: Anthropic,
    *,
    model: str,
    system: list[dict],
    messages: list[dict],
    label: str,
    max_tokens: int = 2048,
    max_rate_limit_retries: int = DEFAULT_MAX_RATE_LIMIT_RETRIES,
):
    """Plain-text sibling to request_with_retries -- no forced tool/schema, since a
    chat turn is free-form prose, not a structured record. Same rate-limit/5xx retry
    loop (a chat reply is exactly the kind of call that can land mid-burst against the
    same API key as a pipeline run)."""
    rate_limit_attempts = 0
    while True:
        try:
            response = client.messages.create(
                model=model, max_tokens=max_tokens, system=system, messages=messages,
            )
        except APIStatusError as exc:
            if not isinstance(exc, RateLimitError) and exc.status_code < 500:
                raise
            if _is_context_overflow(exc):
                raise LLMCallFailure(
                    f"{label}: the text is longer than the model's loaded context window. "
                    "Load the model with a larger context length, or use one with a bigger context window."
                ) from exc
            rate_limit_attempts += 1
            if rate_limit_attempts > max_rate_limit_retries:
                raise LLMCallFailure(
                    f"{label}: rate-limited/server error after {rate_limit_attempts} attempt(s): {exc}"
                ) from exc
            wait = _retry_after_seconds(exc)
            if wait is None:
                wait = 2 ** rate_limit_attempts
            time.sleep(wait + random.uniform(0, 1))
            continue

        text_blocks = [block.text for block in response.content if block.type == "text"]
        if not text_blocks:
            raise LLMCallFailure(f"{label}: model returned no text; stop_reason={response.stop_reason}")
        return "".join(text_blocks), response.usage
