"""Report-first review: the by_report sort, the reader's unpaginated queue, and per-report
progress. The point of by_report is that one report's findings are contiguous, so an
analyst reads each report once instead of revisiting it under every indicator."""

from tests.test_store_findings import FIXTURE_ROOT, _seed_many_datapoints
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.ingestion.loader import load_reports
from triage.schema import Datapoint, RelevanceResult, VerificationStatus


def _seed_two_reports(tmp_path):
    """Report A (relevant_doc.txt): financial_health, leadership, financial_health -- so
    an indicator-first order visits it twice. Report B (mixed_findings_doc.txt):
    leadership, financial_health. Returns (store, a_ids, b_ids); A is ingested first."""
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    docs = {d.filename: d for d in load_reports(FIXTURE_ROOT / "reports")}

    def seed(filename, indicators):
        doc = docs[filename]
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
        ids = store.insert_datapoints(
            doc_id,
            [
                Datapoint(
                    entity_name="Group Alpha", indicator_name=ind,
                    assessment=f"{filename} {ind} {n}.", evidence_quote=f"quote {n}",
                )
                for n, ind in enumerate(indicators)
            ],
            model_version="test", project_config_hash=config.config_hash(),
        )
        for finding_id in ids:
            store.update_verification(finding_id, VerificationStatus.SUPPORTED, "")
        return ids

    a_ids = seed("relevant_doc.txt", ["financial_health", "leadership", "financial_health"])
    b_ids = seed("mixed_findings_doc.txt", ["leadership", "financial_health"])
    return store, a_ids, b_ids


def _doc_ids(rows):
    return [r["document_id"] for r in rows]


def _report_order(store):
    """The order reports are visited in, each listed once."""
    return list(dict.fromkeys(_doc_ids(store.datapoints_with_review(sort="by_report"))))


def _doc_of(store, finding_id):
    return next(r["document_id"] for r in store.datapoints_with_review() if r["id"] == finding_id)


def _contiguous(seq):
    """True if no value reappears after a different value has intervened."""
    seen, prev = set(), object()
    for item in seq:
        if item != prev and item in seen:
            return False
        seen.add(item)
        prev = item
    return True


def test_default_order_revisits_a_report_which_is_what_by_report_fixes(tmp_path):
    store, _a, _b = _seed_two_reports(tmp_path)

    assert not _contiguous(_doc_ids(store.datapoints_with_review(sort="default")))
    assert _contiguous(_doc_ids(store.datapoints_with_review(sort="by_report")))


def test_by_report_groups_a_reports_findings_by_indicator(tmp_path):
    store, a_ids, b_ids = _seed_two_reports(tmp_path)

    rows = store.datapoints_with_review(sort="by_report")
    # Report A first (nothing flagged anywhere -> tie -> ingest order).
    assert [r["id"] for r in rows] == [a_ids[0], a_ids[2], a_ids[1], b_ids[1], b_ids[0]]
    assert [r["indicator_name"] for r in rows[:3]] == ["financial_health", "financial_health", "leadership"]


def test_a_flagged_unreviewed_finding_pulls_its_whole_report_to_the_front(tmp_path):
    store, a_ids, b_ids = _seed_two_reports(tmp_path)
    doc_a, doc_b = _doc_of(store, a_ids[0]), _doc_of(store, b_ids[0])
    assert _report_order(store) == [doc_a, doc_b]

    store.update_verification(b_ids[0], VerificationStatus.OVERSTATED, "note")
    assert _report_order(store) == [doc_b, doc_a]

    # Deciding the flagged finding removes B's priority: it still has an unreviewed
    # finding, but nothing flagged, so the tie with A falls back to ingest order.
    store.set_review(b_ids[0], "dismissed", "")
    assert _report_order(store) == [doc_a, doc_b]


def test_a_finished_report_sinks_below_one_with_work_left(tmp_path):
    store, a_ids, b_ids = _seed_two_reports(tmp_path)
    doc_a, doc_b = _doc_of(store, a_ids[0]), _doc_of(store, b_ids[0])

    for finding_id in a_ids:  # A, which would normally lead, is fully reviewed
        store.set_review(finding_id, "confirmed", "")

    assert _report_order(store) == [doc_b, doc_a]


def test_report_priority_ignores_the_active_filter(tmp_path):
    # B's only flagged finding is its financial_health one. Filtering to leadership must
    # still rank B's leadership finding by B's *whole* state; otherwise a report's
    # position would change with whatever filter happened to be on.
    store, a_ids, b_ids = _seed_two_reports(tmp_path)
    store.update_verification(b_ids[1], VerificationStatus.OVERSTATED, "note")

    rows = store.datapoints_with_review(indicator="leadership", sort="by_report")
    assert [r["id"] for r in rows] == [b_ids[0], a_ids[1]]


def test_finding_queue_matches_the_list_order_and_honours_filters(tmp_path):
    store, a_ids, b_ids = _seed_two_reports(tmp_path)
    store.update_verification(b_ids[0], VerificationStatus.OVERSTATED, "note")
    store.set_review(a_ids[0], "confirmed", "")

    for sort in ("by_report", "needs_review_first", "default"):
        queue = store.finding_queue(sort=sort)
        listed = store.datapoints_with_review(sort=sort)
        assert [q["id"] for q in queue] == [r["id"] for r in listed]
        assert [q["document_id"] for q in queue] == _doc_ids(listed)

    unreviewed = store.finding_queue(review_status="unreviewed", sort="by_report")
    assert a_ids[0] not in [q["id"] for q in unreviewed]
    assert len(unreviewed) == 4

    only_a = store.finding_queue(document_id=_doc_of(store, a_ids[0]), sort="by_report")
    assert {q["id"] for q in only_a} == set(a_ids)


def test_finding_queue_is_not_paginated(tmp_path):
    # The reader's queue must cover the whole filtered set, not one page of it.
    store, _ids = _seed_many_datapoints(tmp_path)
    assert len(store.finding_queue(sort="by_report")) == 5
    assert len(store.datapoints_with_review(sort="by_report", limit=2)) == 2


def test_document_review_progress_counts_per_report(tmp_path):
    store, a_ids, b_ids = _seed_two_reports(tmp_path)
    doc_a, doc_b = _doc_of(store, a_ids[0]), _doc_of(store, b_ids[0])
    store.update_verification(b_ids[0], VerificationStatus.OVERSTATED, "note")
    store.update_verification(b_ids[1], VerificationStatus.UNSUPPORTED, "note")
    store.set_review(a_ids[0], "confirmed", "")
    store.set_review(a_ids[1], "dismissed", "")
    store.set_review(b_ids[0], "dismissed", "")  # a flagged one, now decided

    progress = store.document_review_progress([doc_a, doc_b])
    assert progress[doc_a] == {"total": 3, "reviewed": 2, "flagged_unreviewed": 0}
    assert progress[doc_b] == {"total": 2, "reviewed": 1, "flagged_unreviewed": 1}
    assert store.document_review_progress([]) == {}
