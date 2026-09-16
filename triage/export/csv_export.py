"""Flattens the SQLite datastore into spreadsheet-friendly CSV files, using stdlib
csv only -- no pandas. Aimed at a researcher who isn't necessarily technical: three
files, each with self-explanatory column headers, no nested structure."""

from __future__ import annotations

import csv
from pathlib import Path

from triage.db.store import TriageStore

DATAPOINTS_HEADER = [
    "document_filename", "document_title", "entity_name", "indicator_name",
    "assessment", "evidence_quote", "grounding_status", "verification_status",
    "verification_note", "review_status", "review_source", "extracted_at",
]

RELEVANCE_SUMMARY_HEADER = [
    "filename", "title", "document_relevant", "verdict_source", "entities_mentioned",
    "indicators_touched", "reason_summary",
]

RELEVANCE_ENTITIES_HEADER = [
    "filename", "entity_name", "mentioned", "indicators_touched", "reason",
    "scan_llm_disagreement",
]


def export_datapoints(store: TriageStore, out_path: Path) -> int:
    rows = store.datapoints_with_review()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(DATAPOINTS_HEADER)
        for r in rows:
            writer.writerow([
                r["filename"], r["title"] or "", r["entity_name"], r["indicator_name"],
                r["assessment"], r["evidence_quote"], r["grounding_status"],
                r["verification_status"], r["verification_note"],
                r["review_status"], r["review_source"], r["extracted_at"],
            ])
    return len(rows)


def export_relevance_summary(store: TriageStore, out_path: Path) -> int:
    rows = store.relevance_summary_rows()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(RELEVANCE_SUMMARY_HEADER)
        for r in rows:
            writer.writerow([
                r["filename"], r["title"] or "", bool(r["document_relevant"]), r["verdict_source"],
                r["entities_mentioned"] or "", r["indicators_touched"] or "",
                r["reason_summary"] or "",
            ])
    return len(rows)


def export_relevance_entities(store: TriageStore, out_path: Path) -> int:
    rows = store.relevance_entity_rows()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(RELEVANCE_ENTITIES_HEADER)
        for r in rows:
            writer.writerow([
                r["filename"], r["entity_name"], bool(r["mentioned"]),
                r["indicators_touched"] or "", r["reason"] or "",
                bool(r["scan_llm_disagreement"]),
            ])
    return len(rows)


def export_all(store: TriageStore, out_dir: Path) -> dict[str, int]:
    out_dir = Path(out_dir)
    return {
        "datapoints.csv": export_datapoints(store, out_dir / "datapoints.csv"),
        "relevance_summary.csv": export_relevance_summary(store, out_dir / "relevance_summary.csv"),
        "relevance_entities.csv": export_relevance_entities(store, out_dir / "relevance_entities.csv"),
    }
