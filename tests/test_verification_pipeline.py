from pathlib import Path

from tests.fake_anthropic import FakeClient
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.grounding import check_grounding
from triage.ingestion.loader import load_reports
from triage.llm.prompts import VERIFICATION_TOOL_NAME
from triage.schema import Datapoint, RelevanceResult
from triage.pipeline.verification import run_verification_pass

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"


def _store_with_two_pending_datapoints(tmp_path) -> tuple[TriageStore, int, list[int]]:
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    docs = {d.filename: d for d in load_reports(FIXTURE_ROOT / "reports")}
    doc = docs["relevant_doc.txt"]
    doc_id = store.insert_document(doc)

    verdict = RelevanceResult.model_validate({
        "document_relevant": True,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": True, "indicators_touched": ["financial_health", "leadership"], "reason": "r"},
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
        Datapoint(
            entity_name="Group Alpha", indicator_name="leadership",
            assessment="Group Alpha's leadership has collapsed entirely.",
            evidence_quote="leadership structure appears intact",
        ),
    ]
    for dp in datapoints:
        status, _score = check_grounding(dp.evidence_quote, doc.text)
        dp.grounding_status = status
    ids = store.insert_datapoints(
        doc_id, datapoints, model_version="test", project_config_hash=config.config_hash()
    )
    return store, doc_id, ids


def test_verification_pass_applies_verdicts_by_index(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store, doc_id, ids = _store_with_two_pending_datapoints(tmp_path)

    scripted_input = {
        "verdicts": [
            {"index": 0, "verdict": "supported", "note": ""},
            {
                "index": 1,
                "verdict": "overstated",
                "note": "Quote says leadership 'appears intact', not that it collapsed -- the assessment claims the opposite.",
            },
        ]
    }
    client = FakeClient([{"tool": VERIFICATION_TOOL_NAME, "input": scripted_input}])

    summary = run_verification_pass(config, store, client)
    assert summary.processed == 1
    assert summary.failed == 0

    rows = store.datapoints_for_document(doc_id)
    by_id = {r["id"]: r for r in rows}
    assert by_id[ids[0]]["verification_status"] == "supported"
    assert by_id[ids[1]]["verification_status"] == "overstated"
    assert "collapsed" in by_id[ids[1]]["verification_note"]

    store.close()


def test_verification_pass_skips_when_nothing_pending(tmp_path):
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    store, doc_id, ids = _store_with_two_pending_datapoints(tmp_path)

    client = FakeClient([{"tool": VERIFICATION_TOOL_NAME, "input": {
        "verdicts": [
            {"index": 0, "verdict": "supported", "note": ""},
            {"index": 1, "verdict": "supported", "note": ""},
        ]
    }}])
    run_verification_pass(config, store, client)

    empty_client = FakeClient([])
    summary = run_verification_pass(config, store, empty_client)
    assert summary.processed == 0

    store.close()
