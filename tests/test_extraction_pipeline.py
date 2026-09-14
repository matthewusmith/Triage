from pathlib import Path

from tests.fake_anthropic import FakeClient
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.ingestion.loader import load_reports
from triage.llm.prompts import EXTRACTION_TOOL_NAME
from triage.schema import GroundingStatus, RelevanceResult
from triage.pipeline.extraction import run_extraction_pass

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"


def _store_with_relevant_doc(tmp_path) -> tuple[TriageStore, int]:
    """Seeds a store with relevant_doc.txt already ingested and marked relevant for
    Group Alpha (as if Pass 0 had already run), so extraction can proceed directly."""
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    docs = {d.filename: d for d in load_reports(FIXTURE_ROOT / "reports")}
    doc = docs["relevant_doc.txt"]
    doc_id = store.insert_document(doc)

    verdict = RelevanceResult.model_validate({
        "document_relevant": True,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "r"},
            {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "r"},
        ],
    })
    store.insert_relevance_verdict(
        doc_id, verdict, model_version="test", project_config_hash=config.config_hash(),
        entity_scan_hits=scan_for_entities(doc.text, config),
    )
    return store, doc_id


def test_extraction_pass_grounds_a_real_quote(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store, doc_id = _store_with_relevant_doc(tmp_path)

    scripted_input = {
        "datapoints": [
            {
                "entity_name": "Group Alpha",
                "indicator_name": "financial_health",
                "assessment": "Group Alpha lost funding channels.",
                "evidence_quote": "lost access to two of its primary funding channels",
            }
        ]
    }
    client = FakeClient([{"tool": EXTRACTION_TOOL_NAME, "input": scripted_input}])

    summary = run_extraction_pass(config, store, client)
    assert summary.processed == 1
    assert summary.failed == 0

    rows = store.datapoints_for_document(doc_id)
    assert len(rows) == 1
    assert rows[0]["grounding_status"] == GroundingStatus.CONFIRMED.value
    assert rows[0]["grounding_score"] == 1.0
    assert rows[0]["verification_status"] == "pending"

    store.close()


def test_extraction_pass_flags_fabricated_quote(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store, doc_id = _store_with_relevant_doc(tmp_path)

    scripted_input = {
        "datapoints": [
            {
                "entity_name": "Group Alpha",
                "indicator_name": "financial_health",
                "assessment": "Group Alpha received a large anonymous donation.",
                "evidence_quote": "received a massive anonymous donation from an unnamed benefactor",
            }
        ]
    }
    client = FakeClient([{"tool": EXTRACTION_TOOL_NAME, "input": scripted_input}])

    run_extraction_pass(config, store, client)

    rows = store.datapoints_for_document(doc_id)
    assert rows[0]["grounding_status"] == GroundingStatus.NOT_FOUND.value

    store.close()


def test_extraction_pass_skips_documents_with_no_relevant_entities(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    docs = {d.filename: d for d in load_reports(FIXTURE_ROOT / "reports")}
    doc = docs["irrelevant_doc.txt"]
    doc_id = store.insert_document(doc)
    verdict = RelevanceResult.model_validate({
        "document_relevant": False,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "r"},
            {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "r"},
        ],
    })
    store.insert_relevance_verdict(
        doc_id, verdict, model_version="test", project_config_hash=config.config_hash(),
        entity_scan_hits=scan_for_entities(doc.text, config),
    )

    client = FakeClient([])  # no calls should be made
    summary = run_extraction_pass(config, store, client)
    assert summary.processed == 0
    assert len(client.calls) == 0

    store.close()
