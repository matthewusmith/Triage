from pathlib import Path

from tests.fake_anthropic import FakeClient
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.grounding import check_grounding
from triage.ingestion.loader import load_reports
from triage.llm.prompts import SUMMARY_TOOL_NAME
from triage.pipeline.summarization import run_summarization_pass
from triage.schema import Datapoint, RelevanceResult, VerificationStatus

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"


def _store_with_verified_datapoints(tmp_path) -> TriageStore:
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

    datapoints = [
        Datapoint(
            entity_name="Group Alpha", indicator_name="financial_health",
            assessment="Group Alpha's funding was modestly reduced.",
            evidence_quote="lost access to two of its primary funding channels",
        ),
    ]
    for dp in datapoints:
        status, _score = check_grounding(dp.evidence_quote, doc.text)
        dp.grounding_status = status
    ids = store.insert_datapoints(
        doc_id, datapoints, model_version="test", project_config_hash=config.config_hash()
    )
    store.update_verification(ids[0], VerificationStatus.SUPPORTED, "")
    return store


def test_summarization_pass_stores_summary(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = _store_with_verified_datapoints(tmp_path)

    client = FakeClient([
        {"tool": SUMMARY_TOOL_NAME, "input": {"summary": "Group Alpha's funding has been modestly reduced."}},
    ])
    summary = run_summarization_pass(config, store, client)
    assert summary.processed == 1
    assert summary.failed == 0

    row = store.get_indicator_summary("Group Alpha", "financial_health")
    assert row is not None
    assert "modestly reduced" in row["summary"]

    store.close()


def test_summarization_pass_skips_unchanged_pairs(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = _store_with_verified_datapoints(tmp_path)

    client = FakeClient([
        {"tool": SUMMARY_TOOL_NAME, "input": {"summary": "First pass summary."}},
    ])
    run_summarization_pass(config, store, client)

    empty_client = FakeClient([])
    summary = run_summarization_pass(config, store, empty_client)
    assert summary.processed == 0

    store.close()


def test_summarization_pass_force_regenerates(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store = _store_with_verified_datapoints(tmp_path)

    client = FakeClient([
        {"tool": SUMMARY_TOOL_NAME, "input": {"summary": "First pass summary."}},
    ])
    run_summarization_pass(config, store, client)

    client2 = FakeClient([
        {"tool": SUMMARY_TOOL_NAME, "input": {"summary": "Regenerated summary."}},
    ])
    summary = run_summarization_pass(config, store, client2, force=True)
    assert summary.processed == 1

    row = store.get_indicator_summary("Group Alpha", "financial_health")
    assert row["summary"] == "Regenerated summary."

    store.close()
