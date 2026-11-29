"""Pass 0: relevance triage, plus the deterministic entity-name/alias scan.

The scan (triage.entity_scan.scan_for_entities) always runs and produces
entity_scan_hits for the scan_llm_disagreement cross-check stored alongside every
LLM-judged verdict.

It can also act as an opt-in pre-filter (ProjectConfig.keyword_prefilter, off by
default): when it finds zero matches for every tracked entity/alias, the document is
routed to a cheap fast-path verdict instead of an LLM call. That saves a call per
unmatched report but is blunt -- it needs the name or an alias verbatim, so a report
that says "Hezbollah" when the entity is "Lebanese Hezbollah" is skipped even though
it's plainly on-topic. Hence off by default. When on, it is a routing decision, not a
hard skip: the fast-path result is a normal, visible relevance_verdicts row
(verdict_source='scan_fastpath') listed under "Not used" in the web app, which "Ask the model" (or
`--force`) sends through the full LLM path -- never a silent drop, per PRODUCT.md's
"never hide a flagged finding" principle.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.entity_scan import EntityScanHit, scan_for_entities
from triage.ingestion.loader import Document, load_one
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import (
    build_relevance_system_prompt,
    build_relevance_tool,
    build_relevance_user_message,
)
from triage.pipeline import RunSummary
from triage.pipeline.concurrency import run_concurrent
from triage.schema import RelevanceResult, relevance_result_parser


def run_relevance_pass(
    config: ProjectConfig,
    store: TriageStore,
    client,
    *,
    limit: int | None = None,
    force: bool = False,
    max_concurrency: int | None = None,
    progress: Callable[[int, int], None] | None = None,
    document_ids: list[int] | None = None,
) -> RunSummary:
    """document_ids: judge exactly these reports, replacing any verdict they already
    have (the web app's "Ask the model"). Overrides force/limit, and bypasses the
    keyword pre-filter -- asking the model about a report the pre-filter skipped must
    actually ask the model."""
    summary = RunSummary()

    if document_ids is not None:
        wanted = set(document_ids)
        rows = [r for r in store.all_documents() if r["id"] in wanted and r["ingestion_status"] == "ok"]
    elif force:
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
    max_workers = max_concurrency if max_concurrency is not None else config.model.max_concurrency

    total = len(rows)
    done = 0

    def _tick() -> None:
        nonlocal done
        done += 1
        if progress:
            progress(done, total)

    # Route each document before any LLM call is scheduled. With the opt-in pre-filter
    # on, a zero-match scan skips straight to a fast-path verdict (on this, the main,
    # thread); everything else becomes a pool item.
    use_prefilter = config.keyword_prefilter and document_ids is None
    pool_items: list[tuple[dict, Document, dict[str, EntityScanHit]]] = []
    for row in rows:
        doc = load_one(Path(row["filepath"]))
        if doc.ingestion_status != "ok":
            _tick()
            continue

        scan_hits = scan_for_entities(doc.text, config)
        if use_prefilter and not any(hit.found for hit in scan_hits.values()):
            store.insert_relevance_verdict_fastpath(
                row["id"], scan_hits, project_config_hash=config.config_hash()
            )
            summary.processed += 1
            _tick()
            continue

        pool_items.append((row, doc, scan_hits))

    def worker(item: tuple[dict, Document, dict[str, EntityScanHit]]):
        _row, doc, _scan_hits = item
        messages = [{"role": "user", "content": build_relevance_user_message(doc)}]
        return request_with_retries(
            client,
            model=config.model.name,
            system=system,
            messages=messages,
            tool=tool,
            parse=parse,
            label=f"relevance:{doc.filename}",
            base_max_tokens=config.model.base_max_tokens,
        )

    def on_result(item: tuple[dict, Document, dict[str, EntityScanHit]], result: tuple[RelevanceResult, object]) -> None:
        row, _doc, scan_hits = item
        parsed, usage = result
        store.insert_relevance_verdict(
            row["id"],
            parsed,
            model_version=config.model.name,
            project_config_hash=config.config_hash(),
            entity_scan_hits=scan_hits,
        )
        store.log_llm_call(row["id"], "relevance", usage)
        summary.processed += 1
        _tick()

    def on_failure(item: tuple[dict, Document, dict[str, EntityScanHit]], exc: LLMCallFailure) -> None:
        _row, doc, _scan_hits = item
        summary.failed += 1
        summary.errors.append(f"{doc.filename}: {exc}")
        _tick()

    run_concurrent(pool_items, worker, max_workers=max_workers, on_result=on_result, on_failure=on_failure)

    return summary
