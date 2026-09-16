"""Full ingest -> relevance -> extract -> verify -> export run against the fake
Anthropic client, proving the two independent safety checks catch two different
failure modes: a fabricated quote (grounding) and a real quote paired with an
overstated conclusion (verification)."""

from pathlib import Path

from tests.fake_anthropic import FakeClient
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.export.csv_export import export_all
from triage.ingestion.loader import load_reports
from triage.llm.prompts import EXTRACTION_TOOL_NAME, RELEVANCE_TOOL_NAME, VERIFICATION_TOOL_NAME
from triage.pipeline.extraction import run_extraction_pass
from triage.pipeline.relevance import run_relevance_pass
from triage.pipeline.verification import run_verification_pass

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"

NOT_MENTIONED = lambda name: {"entity_name": name, "mentioned": False, "indicators_touched": [], "reason": "not mentioned"}  # noqa: E731


def test_full_pipeline_catches_both_failure_modes(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()

    for doc in load_reports(FIXTURE_ROOT / "reports"):
        store.insert_document(doc)

    # Processing order is alphabetical by filename:
    #   irrelevant_doc.txt, mixed_findings_doc.txt, relevant_doc.txt
    # irrelevant_doc.txt mentions neither tracked entity anywhere in its text, so the
    # deterministic pre-filter scan fast-paths it (no LLM call) -- only the other two
    # documents make scripted relevance calls. max_concurrency=1 (passed below) keeps
    # each pass's calls in filename order so this script's positions line up.
    scripted = [
        # --- Pass 0: relevance (one call per document with a scan hit) ---
        {  # mixed_findings_doc.txt -- Group Beta, financial_health
            "tool": RELEVANCE_TOOL_NAME,
            "input": {
                "document_relevant": True,
                "entities": [
                    NOT_MENTIONED("Group Alpha"),
                    {"entity_name": "Group Beta", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "finances discussed"},
                ],
            },
        },
        {  # relevant_doc.txt -- Group Alpha, financial_health + leadership
            "tool": RELEVANCE_TOOL_NAME,
            "input": {
                "document_relevant": True,
                "entities": [
                    {"entity_name": "Group Alpha", "mentioned": True, "indicators_touched": ["financial_health", "leadership"], "reason": "funding and leadership discussed"},
                    NOT_MENTIONED("Group Beta"),
                ],
            },
        },
        # --- Pass 1: extraction (one call per relevant document) ---
        {  # mixed_findings_doc.txt -- one faithful datapoint
            "tool": EXTRACTION_TOOL_NAME,
            "input": {
                "datapoints": [
                    {
                        "entity_name": "Group Beta", "indicator_name": "financial_health",
                        "assessment": "Group Beta's finances are stable this quarter.",
                        "evidence_quote": "finances appear stable this quarter",
                    }
                ]
            },
        },
        {  # relevant_doc.txt -- one fabricated quote, one real-quote-but-overstated
            "tool": EXTRACTION_TOOL_NAME,
            "input": {
                "datapoints": [
                    {
                        "entity_name": "Group Alpha", "indicator_name": "financial_health",
                        "assessment": "Group Alpha secured a major new funding partnership with a foreign government.",
                        "evidence_quote": "secured a major new funding partnership with a foreign government",
                    },
                    {
                        "entity_name": "Group Alpha", "indicator_name": "leadership",
                        "assessment": "Group Alpha's leadership has been completely overhauled.",
                        "evidence_quote": "leadership structure appears intact",
                    },
                ]
            },
        },
        # --- Pass 2: verification (one call per document with pending datapoints) ---
        {  # mixed_findings_doc.txt -- the one datapoint is faithful
            "tool": VERIFICATION_TOOL_NAME,
            "input": {"verdicts": [{"index": 0, "verdict": "supported", "note": ""}]},
        },
        {  # relevant_doc.txt -- fabricated-quote finding is unsupported; overstated one flagged
            "tool": VERIFICATION_TOOL_NAME,
            "input": {
                "verdicts": [
                    {"index": 0, "verdict": "unsupported", "note": "The document does not mention any funding partnership."},
                    {"index": 1, "verdict": "overstated", "note": "The quote says leadership 'appears intact', not that it was overhauled."},
                ]
            },
        },
    ]
    client = FakeClient(scripted)

    run_relevance_pass(config, store, client, max_concurrency=1)
    run_extraction_pass(config, store, client, max_concurrency=1)
    run_verification_pass(config, store, client, max_concurrency=1)

    out_dir = tmp_path / "exports"
    export_all(store, out_dir)

    import csv
    with open(out_dir / "datapoints.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 3

    fabricated = next(r for r in rows if r["evidence_quote"].startswith("secured a major"))
    assert fabricated["grounding_status"] == "not_found"
    assert fabricated["verification_status"] == "unsupported"

    overstated = next(r for r in rows if r["evidence_quote"] == "leadership structure appears intact")
    assert overstated["grounding_status"] == "confirmed"
    assert overstated["verification_status"] == "overstated"

    faithful = next(r for r in rows if r["entity_name"] == "Group Beta")
    assert faithful["grounding_status"] == "confirmed"
    assert faithful["verification_status"] == "supported"

    store.close()
