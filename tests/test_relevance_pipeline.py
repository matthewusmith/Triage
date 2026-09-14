from pathlib import Path

from tests.fake_anthropic import FakeClient
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.ingestion.loader import load_reports
from triage.llm.prompts import RELEVANCE_TOOL_NAME
from triage.pipeline.relevance import run_relevance_pass

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"


def _seeded_store(tmp_path) -> TriageStore:
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    for doc in load_reports(FIXTURE_ROOT / "reports"):
        store.insert_document(doc)
    return store


def test_relevance_pass_writes_expected_rows(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = _seeded_store(tmp_path)

    # Three documents ingested (relevant_doc, irrelevant_doc, mixed_findings_doc),
    # processed in filename order -- one canned relevance verdict each.
    scripted = [
        {  # irrelevant_doc.txt
            "tool": RELEVANCE_TOOL_NAME,
            "input": {
                "document_relevant": False,
                "entities": [
                    {"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"},
                    {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"},
                ],
            },
        },
        {  # mixed_findings_doc.txt
            "tool": RELEVANCE_TOOL_NAME,
            "input": {
                "document_relevant": True,
                "entities": [
                    {"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"},
                    {"entity_name": "Group Beta", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "finances discussed"},
                ],
            },
        },
        {  # relevant_doc.txt
            "tool": RELEVANCE_TOOL_NAME,
            "input": {
                "document_relevant": True,
                "entities": [
                    {"entity_name": "Group Alpha", "mentioned": True, "indicators_touched": ["financial_health", "leadership"], "reason": "funding and leadership discussed"},
                    {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"},
                ],
            },
        },
    ]
    client = FakeClient(scripted)

    summary = run_relevance_pass(config, store, client)

    assert summary.processed == 3
    assert summary.failed == 0

    counts = store.summary_counts()
    assert counts["relevance_done"] == 3
    assert counts["relevant_documents"] == 2

    relevant_doc = next(d for d in store.all_documents() if d["filename"] == "relevant_doc.txt")
    entities = store.relevant_entities_for(relevant_doc["id"])
    assert entities == ["Group Alpha"]

    store.close()


def test_relevance_pass_skips_already_processed_documents(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = _seeded_store(tmp_path)

    minimal_input = {
        "document_relevant": False,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "n/a"},
            {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "n/a"},
        ],
    }
    client = FakeClient([{"tool": RELEVANCE_TOOL_NAME, "input": minimal_input}] * 3)
    run_relevance_pass(config, store, client)

    # A second run with no scripted calls left should process nothing (all docs
    # already have a relevance_verdicts row) -- proves resumability.
    empty_client = FakeClient([])
    summary = run_relevance_pass(config, store, empty_client)
    assert summary.processed == 0
    assert summary.failed == 0

    store.close()


def test_relevance_pass_respects_limit(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = _seeded_store(tmp_path)

    minimal_input = {
        "document_relevant": False,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "n/a"},
            {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "n/a"},
        ],
    }
    client = FakeClient([{"tool": RELEVANCE_TOOL_NAME, "input": minimal_input}])
    summary = run_relevance_pass(config, store, client, limit=1)
    assert summary.processed == 1

    store.close()
