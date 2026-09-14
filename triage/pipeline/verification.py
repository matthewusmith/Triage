"""Pass 2: checks each datapoint's assessment against its own evidence_quote (and the
document context). The deterministic grounding check in Pass 1 only proves a quote is
real; this catches a real quote paired with an overstated or unsupported conclusion."""

from __future__ import annotations

from pathlib import Path

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.ingestion.loader import load_one
from triage.llm.client import LLMCallFailure, request_with_retries
from triage.llm.prompts import (
    build_verification_system_prompt,
    build_verification_tool,
    build_verification_user_message,
)
from triage.pipeline import RunSummary
from triage.schema import VerificationStatus, verification_result_parser


def run_verification_pass(
    config: ProjectConfig,
    store: TriageStore,
    client,
    *,
    limit: int | None = None,
    force: bool = False,
) -> RunSummary:
    summary = RunSummary()

    if force:
        rows = [r for r in store.all_documents() if store.datapoints_for_document(r["id"])]
    else:
        rows = store.documents_needing_verification()
    if limit:
        rows = rows[:limit]

    if not rows:
        return summary

    system = build_verification_system_prompt()
    tool = build_verification_tool()

    for row in rows:
        all_datapoints = store.datapoints_for_document(row["id"])
        datapoints = (
            all_datapoints if force else [d for d in all_datapoints if d["verification_status"] == "pending"]
        )
        if not datapoints:
            continue

        doc = load_one(Path(row["filepath"]))
        if doc.ingestion_status != "ok":
            continue

        findings = [
            {
                "entity_name": d["entity_name"],
                "indicator_name": d["indicator_name"],
                "assessment": d["assessment"],
                "evidence_quote": d["evidence_quote"],
            }
            for d in datapoints
        ]
        messages = [{"role": "user", "content": build_verification_user_message(doc, findings)}]
        parse = verification_result_parser(len(findings))

        try:
            result, usage = request_with_retries(
                client,
                model=config.model.name,
                system=system,
                messages=messages,
                tool=tool,
                parse=parse,
                label=f"verification:{doc.filename}",
                base_max_tokens=config.model.base_max_tokens,
            )
        except LLMCallFailure as exc:
            summary.failed += 1
            summary.errors.append(f"{doc.filename}: {exc}")
            continue

        for verdict in result.verdicts:
            dp_row = datapoints[verdict.index]
            store.update_verification(dp_row["id"], verdict.verdict, verdict.note)

        store.log_llm_call(row["id"], "verification", usage)
        summary.processed += 1

    return summary
