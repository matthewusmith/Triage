"""Pass 1: indicator extraction, immediately followed by the deterministic grounding
check against the source document (no extra LLM call)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.grounding import check_grounding
from triage.ingestion.loader import Document, load_one
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import (
    build_extraction_system_prompt,
    build_extraction_tool,
    build_extraction_user_message,
)
from triage.pipeline import RunSummary
from triage.pipeline.concurrency import run_concurrent
from triage.schema import ExtractionResult, extraction_result_parser


def run_extraction_pass(
    config: ProjectConfig,
    store: TriageStore,
    client,
    *,
    limit: int | None = None,
    force: bool = False,
    max_concurrency: int | None = None,
    progress: Callable[[int, int], None] | None = None,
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
    max_workers = max_concurrency if max_concurrency is not None else config.model.max_concurrency

    total = len(rows)
    done = 0

    def _tick() -> None:
        nonlocal done
        done += 1
        if progress:
            progress(done, total)

    pool_items: list[tuple[dict, Document, list[str]]] = []
    for row in rows:
        doc = load_one(Path(row["filepath"]))
        if doc.ingestion_status != "ok":
            _tick()
            continue

        relevant_entities = store.relevant_entities_for(row["id"])
        if not relevant_entities:
            _tick()
            continue

        pool_items.append((row, doc, relevant_entities))

    def worker(item: tuple[dict, Document, list[str]]):
        _row, doc, relevant_entities = item
        messages = [{"role": "user", "content": build_extraction_user_message(doc, relevant_entities)}]
        return request_with_retries(
            client,
            model=config.model.name,
            system=system,
            messages=messages,
            tool=tool,
            parse=parse,
            label=f"extraction:{doc.filename}",
            base_max_tokens=config.model.base_max_tokens,
        )

    def on_result(item: tuple[dict, Document, list[str]], result: tuple[ExtractionResult, object]) -> None:
        row, doc, _relevant_entities = item
        parsed, usage = result

        scores: list[float | None] = []
        for dp in parsed.datapoints:
            status, score = check_grounding(dp.evidence_quote, doc.text)
            dp.grounding_status = status
            scores.append(score)

        ids = store.insert_datapoints(
            row["id"], parsed.datapoints,
            model_version=config.model.name,
            project_config_hash=config.config_hash(),
        )
        for dp_id, score in zip(ids, scores):
            store.set_grounding_score(dp_id, score)

        store.log_llm_call(row["id"], "extraction", usage)
        summary.processed += 1
        _tick()

    def on_failure(item: tuple[dict, Document, list[str]], exc: LLMCallFailure) -> None:
        _row, doc, _relevant_entities = item
        summary.failed += 1
        summary.errors.append(f"{doc.filename}: {exc}")
        _tick()

    run_concurrent(pool_items, worker, max_workers=max_workers, on_result=on_result, on_failure=on_failure)

    return summary
