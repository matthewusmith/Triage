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
from typing import Callable, TypeVar

from anthropic import Anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

MAX_TOKENS_CEILING = 32000
DEFAULT_MAX_TRUNCATION_RETRIES = 2
DEFAULT_MAX_VALIDATION_RETRIES = 3

T = TypeVar("T", bound=BaseModel)

_dotenv_loaded = False


class LLMCallFailure(RuntimeError):
    """Raised when a stage's LLM call can't be completed after retries. Callers catch
    this per-document so one bad document doesn't abort an entire run."""


def get_client() -> Anthropic:
    global _dotenv_loaded
    if not _dotenv_loaded:
        load_dotenv()
        _dotenv_loaded = True
    return Anthropic()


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
):
    """Calls messages.create with a single forced tool, retrying on truncation
    (doubling max_tokens) and on schema-validation failure (feeding the error back as
    an error tool_result so the model self-corrects). Returns (parsed_model, usage).

    Raises LLMCallFailure if retries are exhausted.
    """
    current_max_tokens = base_max_tokens
    truncation_attempts = 0
    validation_attempts = 0
    local_messages = list(messages)

    while True:
        response = client.messages.create(
            model=model,
            max_tokens=current_max_tokens,
            system=system,
            tools=[tool],
            tool_choice={"type": "tool", "name": tool["name"]},
            messages=local_messages,
        )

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
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_use.id,
                            "content": (
                                f"Your input did not match the required schema:\n{exc}\n"
                                f"Call {tool['name']} again with corrected input."
                            ),
                            "is_error": True,
                        }
                    ],
                },
            ]
            continue

        return parsed, response.usage
