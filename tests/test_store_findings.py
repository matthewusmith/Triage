"""Store-level tests for the review-UX-at-volume additions: pagination, sorting, the
verification_status filter moving into SQL (needed for correct pagination), and
confidence-based auto-triage."""

from pathlib import Path

from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.grounding import check_grounding
from triage.ingestion.loader import load_reports
from triage.schema import Datapoint, GroundingStatus, RelevanceResult, VerificationStatus

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"


def _seed_many_datapoints(tmp_path) -> tuple[TriageStore, list[int]]:
    """Seeds relevant_doc.txt with five Group Alpha/financial_health datapoints in
    varying grounding/verification states, for pagination/sort/filter tests."""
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
            assessment=f"Assessment {i}.",
            evidence_quote="lost access to two of its primary funding channels",
        )
        for i in range(5)
    ]
    for dp in datapoints:
        status, _score = check_grounding(dp.evidence_quote, doc.text)
        dp.grounding_status = status
    ids = store.insert_datapoints(doc_id, datapoints, model_version="test", project_config_hash=config.config_hash())

    # ids[0], ids[1]: supported (auto-triage eligible once unreviewed)
    # ids[2]: overstated (flagged)
    # ids[3]: unsupported (flagged)
    # ids[4]: supported, but already confirmed by a human -- must stay untouched
    store.update_verification(ids[0], VerificationStatus.SUPPORTED, "")
    store.update_verification(ids[1], VerificationStatus.SUPPORTED, "")
    store.update_verification(ids[2], VerificationStatus.OVERSTATED, "overstated note")
    store.update_verification(ids[3], VerificationStatus.UNSUPPORTED, "unsupported note")
    store.update_verification(ids[4], VerificationStatus.SUPPORTED, "")
    store.set_review(ids[4], "confirmed", "Looks right.", source="human")

    return store, ids


def test_pagination_returns_stable_pages_covering_every_row(tmp_path):
    store, ids = _seed_many_datapoints(tmp_path)

    total = store.count_datapoints_with_review(entity="Group Alpha")
    assert total == 5

    page1 = store.datapoints_with_review(entity="Group Alpha", limit=2, offset=0)
    page2 = store.datapoints_with_review(entity="Group Alpha", limit=2, offset=2)
    page3 = store.datapoints_with_review(entity="Group Alpha", limit=2, offset=4)

    assert len(page1) == 2
    assert len(page2) == 2
    assert len(page3) == 1
    all_ids = [r["id"] for r in page1] + [r["id"] for r in page2] + [r["id"] for r in page3]
    assert sorted(all_ids) == sorted(ids)

    store.close()


def test_verification_status_filter_applies_before_pagination(tmp_path):
    """The verification filter must run in SQL, not after fetching a page in Python
    -- otherwise a page can come back short or empty even when matching rows exist
    on a later page."""
    store, ids = _seed_many_datapoints(tmp_path)

    total = store.count_datapoints_with_review(entity="Group Alpha", verification_status="supported")
    assert total == 3  # ids[0], ids[1], ids[4]

    page = store.datapoints_with_review(
        entity="Group Alpha", verification_status="supported", limit=2, offset=0
    )
    assert len(page) == 2
    assert all(r["verification_status"] == "supported" for r in page)

    store.close()


def test_needs_review_first_sort_bubbles_flagged_and_unreviewed_up(tmp_path):
    store, ids = _seed_many_datapoints(tmp_path)

    rows = store.datapoints_with_review(entity="Group Alpha", sort="needs_review_first")
    statuses = [(r["id"], r["verification_status"], r["review_status"]) for r in rows]

    # The two flagged (overstated/unsupported) findings come first; the already
    # human-confirmed supported one (ids[4]) sorts last since it's both supported
    # and reviewed.
    flagged_ids = {ids[2], ids[3]}
    assert {row[0] for row in statuses[:2]} == flagged_ids
    assert statuses[-1][0] == ids[4]

    store.close()


def test_auto_triage_only_touches_unreviewed_matching_rows(tmp_path):
    store, ids = _seed_many_datapoints(tmp_path)

    candidates = store.auto_triage_candidates(entity="Group Alpha")
    candidate_ids = {r["id"] for r in candidates}
    # ids[0], ids[1] are supported + confirmed grounding + unreviewed -> eligible.
    # ids[4] matches grounding/verification too, but was already human-confirmed.
    assert candidate_ids == {ids[0], ids[1]}

    count = store.apply_auto_triage(entity="Group Alpha")
    assert count == 2

    rows = {r["id"]: r for r in store.datapoints_with_review(entity="Group Alpha")}
    assert rows[ids[0]]["review_status"] == "confirmed"
    assert rows[ids[0]]["review_source"] == "auto_rule"
    assert rows[ids[1]]["review_source"] == "auto_rule"
    # The already-human-reviewed one is untouched, not overwritten.
    assert rows[ids[4]]["review_source"] == "human"
    assert rows[ids[4]]["review_note"] == "Looks right."

    # Re-running finds nothing left to do -- both eligible rows are no longer
    # unreviewed.
    assert store.apply_auto_triage(entity="Group Alpha") == 0

    store.close()


def test_overriding_an_auto_triaged_finding_flips_source_back_to_human(tmp_path):
    store, ids = _seed_many_datapoints(tmp_path)
    store.apply_auto_triage(entity="Group Alpha")

    row = next(r for r in store.datapoints_with_review(entity="Group Alpha") if r["id"] == ids[0])
    assert row["review_source"] == "auto_rule"

    store.set_review(ids[0], "dismissed", "Actually don't trust this one.", source="human")

    row = next(r for r in store.datapoints_with_review(entity="Group Alpha") if r["id"] == ids[0])
    assert row["review_status"] == "dismissed"
    assert row["review_source"] == "human"
    assert row["review_note"] == "Actually don't trust this one."

    store.close()
