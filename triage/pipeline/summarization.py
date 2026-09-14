"""Pass 3: rolls up all datapoints for one (entity, indicator) pair into the one-to-two
sentence summary shown on the analyst's overview. Unlike passes 0-2, this operates on
already-extracted/verified datapoints across every document, not on source text -- so
it's a cheap, single call per (entity, indicator) pair, not per document."""

from __future__ import annotations

import hashlib

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import (
    build_summary_system_prompt,
    build_summary_tool,
    build_summary_user_message,
)
from triage.pipeline import RunSummary
from triage.schema import IndicatorSummaryResult


def _ids_hash(ids: list[int]) -> str:
    return hashlib.sha256(",".join(str(i) for i in sorted(ids)).encode("utf-8")).hexdigest()


def run_summarization_pass(config: ProjectConfig, store: TriageStore, client, *, force: bool = False) -> RunSummary:
    summary = RunSummary()
    pairs = store.entity_indicator_pairs()
    if not pairs:
        return summary

    system = build_summary_system_prompt()
    tool = build_summary_tool()

    for entity_name, indicator_name in pairs:
        rows = store.datapoints_for(entity=entity_name, indicator=indicator_name)
        ids_hash = _ids_hash([r["id"] for r in rows])

        if not force:
            existing = store.get_indicator_summary(entity_name, indicator_name)
            if existing and existing["datapoint_ids_hash"] == ids_hash:
                continue

        findings = [
            {
                "verification_status": r["verification_status"],
                "assessment": r["assessment"],
                "verification_note": r["verification_note"],
            }
            for r in rows
        ]
        messages = [
            {"role": "user", "content": build_summary_user_message(entity_name, indicator_name, findings)}
        ]

        try:
            result, usage = request_with_retries(
                client,
                model=config.model.name,
                system=system,
                messages=messages,
                tool=tool,
                parse=IndicatorSummaryResult.model_validate,
                label=f"summarize:{entity_name}:{indicator_name}",
                base_max_tokens=config.model.base_max_tokens,
            )
        except LLMCallFailure as exc:
            summary.failed += 1
            summary.errors.append(f"{entity_name}/{indicator_name}: {exc}")
            continue

        store.set_indicator_summary(entity_name, indicator_name, result.summary, ids_hash)
        store.log_llm_call(None, "summarization", usage)
        summary.processed += 1

    return summary
