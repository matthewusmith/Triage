"""Pass 0: relevance triage, plus the deterministic entity-name/alias cross-check."""

from __future__ import annotations

from pathlib import Path

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.ingestion.loader import load_one
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import (
    build_relevance_system_prompt,
    build_relevance_tool,
    build_relevance_user_message,
)
from triage.pipeline import RunSummary
from triage.schema import relevance_result_parser


def run_relevance_pass(
    config: ProjectConfig,
    store: TriageStore,
    client,
    *,
    limit: int | None = None,
    force: bool = False,
) -> RunSummary:
    summary = RunSummary()

    if force:
        rows = [r for r in store.all_documents() if r["ingestion_status"] == "ok"]
        if limit:
            rows = rows[:limit]
    else:
        rows = store.documents_needing_relevance(limit=limit)

    if not rows:
        return summary

    system = build_relevance_system_prompt(config)
    tool = build_relevance_tool(config)
    parse = relevance_result_parser(config.entity_names(), config.indicator_names())

    for row in rows:
        doc = load_one(Path(row["filepath"]))
        if doc.ingestion_status != "ok":
            continue

        messages = [{"role": "user", "content": build_relevance_user_message(doc)}]
        try:
            result, usage = request_with_retries(
                client,
                model=config.model.name,
                system=system,
                messages=messages,
                tool=tool,
                parse=parse,
                label=f"relevance:{doc.filename}",
                base_max_tokens=config.model.base_max_tokens,
            )
        except LLMCallFailure as exc:
            summary.failed += 1
            summary.errors.append(f"{doc.filename}: {exc}")
            continue

        scan_hits = scan_for_entities(doc.text, config)
        store.insert_relevance_verdict(
            row["id"],
            result,
            model_version=config.model.name,
            project_config_hash=config.config_hash(),
            entity_scan_hits=scan_hits,
        )
        store.log_llm_call(row["id"], "relevance", usage)
        summary.processed += 1

    return summary
