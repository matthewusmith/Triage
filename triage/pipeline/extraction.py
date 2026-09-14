"""Pass 1: indicator extraction, immediately followed by the deterministic grounding
check against the source document (no extra LLM call)."""

from __future__ import annotations

from pathlib import Path

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.grounding import check_grounding
from triage.ingestion.loader import load_one
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import (
    build_extraction_system_prompt,
    build_extraction_tool,
    build_extraction_user_message,
)
from triage.pipeline import RunSummary
from triage.schema import extraction_result_parser


def run_extraction_pass(
    config: ProjectConfig,
    store: TriageStore,
    client,
    *,
    limit: int | None = None,
    force: bool = False,
) -> RunSummary:
    summary = RunSummary()

    if force:
        rows = [r for r in store.all_documents() if store.relevant_entities_for(r["id"])]
        if limit:
            rows = rows[:limit]
    else:
        rows = store.documents_needing_extraction(limit=limit)

    if not rows:
        return summary

    system = build_extraction_system_prompt(config)
    tool = build_extraction_tool(config)
    parse = extraction_result_parser(config.entity_names(), config.indicator_names())

    for row in rows:
        doc = load_one(Path(row["filepath"]))
        if doc.ingestion_status != "ok":
            continue

        relevant_entities = store.relevant_entities_for(row["id"])
        if not relevant_entities:
            continue

        messages = [{"role": "user", "content": build_extraction_user_message(doc, relevant_entities)}]
        try:
            result, usage = request_with_retries(
                client,
                model=config.model.name,
                system=system,
                messages=messages,
                tool=tool,
                parse=parse,
                label=f"extraction:{doc.filename}",
                base_max_tokens=config.model.base_max_tokens,
            )
        except LLMCallFailure as exc:
            summary.failed += 1
            summary.errors.append(f"{doc.filename}: {exc}")
            continue

        scores: list[float | None] = []
        for dp in result.datapoints:
            status, score = check_grounding(dp.evidence_quote, doc.text)
            dp.grounding_status = status
            scores.append(score)

        ids = store.insert_datapoints(
            row["id"], result.datapoints,
            model_version=config.model.name,
            project_config_hash=config.config_hash(),
        )
        for dp_id, score in zip(ids, scores):
            store.set_grounding_score(dp_id, score)

        store.log_llm_call(row["id"], "extraction", usage)
        summary.processed += 1

    return summary
