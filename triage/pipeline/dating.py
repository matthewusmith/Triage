"""Backfill pass: dates findings that were extracted before extraction recorded an
event_date. One call per report, batching all of that report's undated findings, and the
same shape as verification -- so existing findings keep their ids, and with them any
analyst review. Findings extracted from now on arrive already dated, which makes this a
no-op for them."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.ingestion.loader import Document, load_one
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import build_dating_system_prompt, build_dating_tool, build_dating_user_message
from triage.pipeline import RunSummary
from triage.pipeline.concurrency import run_concurrent
from triage.schema import DatingResult, dating_result_parser


def run_dating_pass(
    config: ProjectConfig,
    store: TriageStore,
    client,
    *,
    limit: int | None = None,
    max_concurrency: int | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> RunSummary:
    summary = RunSummary()
    rows = store.documents_needing_dating(limit=limit)
    if not rows:
        return summary

    system = build_dating_system_prompt()
    tool = build_dating_tool()
    max_workers = max_concurrency if max_concurrency is not None else config.model.max_concurrency

    total = len(rows)
    done = 0

    def _tick() -> None:
        nonlocal done
        done += 1
        if progress:
            progress(done, total)

    pool_items: list[tuple[dict, Document, list, list[dict]]] = []
    for row in rows:
        datapoints = [d for d in store.datapoints_for_document(row["id"]) if d["event_date"] is None]
        if not datapoints:
            _tick()
            continue
        doc = load_one(Path(row["filepath"]))
        if doc.ingestion_status != "ok":
            _tick()
            continue
        findings = [{"assessment": d["assessment"], "evidence_quote": d["evidence_quote"]} for d in datapoints]
        pool_items.append((row, doc, datapoints, findings))

    def worker(item):
        _row, doc, _datapoints, findings = item
        messages = [{"role": "user", "content": build_dating_user_message(doc, findings)}]
        return request_with_retries(
            client,
            model=config.model.name,
            system=system,
            messages=messages,
            tool=tool,
            parse=dating_result_parser(len(findings)),
            label=f"dating:{doc.filename}",
            base_max_tokens=config.model.base_max_tokens,
        )

    def on_result(item, result: tuple[DatingResult, object]) -> None:
        row, _doc, datapoints, _findings = item
        parsed, usage = result
        for answer in parsed.dates:
            store.update_event_date(datapoints[answer.index]["id"], answer.event_date)
        store.log_llm_call(row["id"], "dating", usage)
        summary.processed += 1
        _tick()

    def on_failure(item, exc: LLMCallFailure) -> None:
        _row, doc, _datapoints, _findings = item
        summary.failed += 1
        summary.errors.append(f"{doc.filename}: {exc}")
        _tick()

    run_concurrent(pool_items, worker, max_workers=max_workers, on_result=on_result, on_failure=on_failure)
    return summary
