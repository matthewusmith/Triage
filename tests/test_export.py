import csv
from pathlib import Path

from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.export.csv_export import export_all
from triage.ingestion.loader import load_reports
from triage.schema import Datapoint, GroundingStatus, RelevanceResult

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"


def _seed(tmp_path) -> TriageStore:
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    docs = {d.filename: d for d in load_reports(FIXTURE_ROOT / "reports")}
    doc = docs["relevant_doc.txt"]
    doc_id = store.insert_document(doc)

    verdict = RelevanceResult.model_validate({
        "document_relevant": True,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "funding discussed"},
            {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"},
        ],
    })
    store.insert_relevance_verdict(
        doc_id, verdict, model_version="test", project_config_hash=config.config_hash(),
        entity_scan_hits=scan_for_entities(doc.text, config),
    )

    dp = Datapoint(
        entity_name="Group Alpha", indicator_name="financial_health",
        assessment="Group Alpha lost funding channels.",
        evidence_quote="lost access to two of its primary funding channels",
        grounding_status=GroundingStatus.CONFIRMED,  # normally set by the extraction pipeline's grounding check
    )
    store.insert_datapoints(doc_id, [dp], model_version="test", project_config_hash=config.config_hash())
    return store


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_export_all_writes_three_csv_files(tmp_path):
    store = _seed(tmp_path)
    out_dir = tmp_path / "exports"
    counts = export_all(store, out_dir)

    assert counts["datapoints.csv"] == 1
    assert counts["relevance_summary.csv"] == 1
    assert counts["relevance_entities.csv"] == 2  # one row per document x entity

    dp_rows = _read_csv(out_dir / "datapoints.csv")
    assert len(dp_rows) == 1
    assert dp_rows[0]["entity_name"] == "Group Alpha"
    assert dp_rows[0]["indicator_name"] == "financial_health"
    assert dp_rows[0]["grounding_status"] == "confirmed"
    assert dp_rows[0]["verification_status"] == "pending"

    summary_rows = _read_csv(out_dir / "relevance_summary.csv")
    assert summary_rows[0]["filename"] == "relevant_doc.txt"
    assert summary_rows[0]["document_relevant"] == "True"

    entity_rows = _read_csv(out_dir / "relevance_entities.csv")
    by_entity = {r["entity_name"]: r for r in entity_rows}
    assert by_entity["Group Alpha"]["mentioned"] == "True"
    assert by_entity["Group Beta"]["mentioned"] == "False"

    store.close()
