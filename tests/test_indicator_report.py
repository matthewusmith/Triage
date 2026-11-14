"""Event dates, the dating backfill, and the sourced indicator report (rubric, validation,
staleness, HTTP surface)."""

import json
from pathlib import Path

import pytest

from tests.fake_anthropic import FakeClient
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.ingestion.loader import load_reports
from triage.llm.prompts import DATING_TOOL_NAME, REPORT_TOOL_NAME
from triage.pipeline.dating import run_dating_pass
from triage.pipeline.reports import (
    evidence_hash,
    gather_evidence,
    generate_indicator_report,
    load_report_payload,
    score_claim,
)
from triage.schema import Datapoint, GroundingStatus, IndicatorReportResult, VerificationStatus, validate_event_date

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"
ENTITY, INDICATOR = "Group Alpha", "financial_health"


# --- event_date validation ---------------------------------------------------------------


@pytest.mark.parametrize("value", ["", "2026", "2026-09", "2026-09-26", "  2026-09  "])
def test_valid_event_dates(value):
    assert validate_event_date(value) == value.strip()


@pytest.mark.parametrize("value", ["last Tuesday", "2026-13", "2026-02-31", "26-09-2026", "2026-9"])
def test_invalid_event_dates_are_rejected(value):
    with pytest.raises(ValueError):
        validate_event_date(value)


# --- fixtures ------------------------------------------------------------------------------


def _store(tmp_path, *, event_date="2026-09-01", n_docs=2, verification=VerificationStatus.SUPPORTED):
    """One finding per report, each in a different (header-less => distinct) source."""
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    config = load_project_config(FIXTURE_ROOT / "project.yaml")
    docs = load_reports(FIXTURE_ROOT / "reports")[:n_docs]
    ids = []
    for doc in docs:
        doc_id = store.insert_document(doc)
        dp = Datapoint(
            entity_name=ENTITY, indicator_name=INDICATOR,
            assessment=f"Finding from {doc.filename}.", evidence_quote="a quote",
            event_date=event_date or "", grounding_status=GroundingStatus.CONFIRMED, verification_status=verification,
        )
        ids += store.insert_datapoints(doc_id, [dp], model_version="test", project_config_hash=config.config_hash())
    if event_date is None:  # a finding that predates event dates
        store.conn.execute("UPDATE datapoints SET event_date = NULL")
        store.conn.commit()
    return store, config, ids


def _report_input(ids, confidence="high"):
    claim = {"text": "Funding fell.", "finding_ids": ids, "confidence": confidence, "confidence_reason": "Reported twice."}
    return {
        "bottom_line": claim,
        "sections": [{"heading": "Funding fell", "claim": claim, "support": [{"text": "One detail.", "finding_ids": ids[:1]}]}],
        "conflicts": [],
        "gaps": ["Nothing on seizures."],
        "timeline": [{"label": "Funding fell", "finding_ids": ids}],
    }


# --- dating pass -----------------------------------------------------------------------------


def test_new_findings_are_stored_dated(tmp_path):
    store, _config, ids = _store(tmp_path, event_date="")
    # Datapoint's default is '' (extraction answered "not stated"), which is NOT NULL.
    assert store.documents_needing_dating() == []
    store.close()


def test_dating_pass_fills_in_only_undated_findings(tmp_path):
    store, config, ids = _store(tmp_path, event_date=None)
    assert len(store.documents_needing_dating()) == 2

    client = FakeClient([
        {"tool": DATING_TOOL_NAME, "input": {"dates": [{"index": 0, "event_date": "2026-09"}]}},
        {"tool": DATING_TOOL_NAME, "input": {"dates": [{"index": 0, "event_date": ""}]}},
    ], match_by_content=False)
    summary = run_dating_pass(config, store, client, max_concurrency=1)
    assert summary.processed == 2 and summary.failed == 0

    dates = [r["event_date"] for r in store.datapoints_for(entity=ENTITY, indicator=INDICATOR)]
    assert sorted(dates) == ["", "2026-09"]  # '' is an answer ("the report doesn't say"), not "undated"
    assert store.documents_needing_dating() == []

    # Nothing left to date -> no further model call.
    assert run_dating_pass(config, store, FakeClient([])).processed == 0
    store.close()


def test_dating_pass_retries_a_bad_date(tmp_path):
    store, config, _ids = _store(tmp_path, event_date=None, n_docs=1)
    client = FakeClient([
        {"tool": DATING_TOOL_NAME, "input": {"dates": [{"index": 0, "event_date": "last Tuesday"}]}},
        {"tool": DATING_TOOL_NAME, "input": {"dates": [{"index": 0, "event_date": "2026-09-23"}]}},
    ])
    assert run_dating_pass(config, store, client).processed == 1
    assert store.datapoints_for(entity=ENTITY)[0]["event_date"] == "2026-09-23"
    store.close()


# --- confidence rubric -----------------------------------------------------------------------


def _ev(id, *, outlet="a.com", verification="supported", grounding="confirmed", review="unreviewed"):
    return {"id": id, "outlet": outlet, "filename": f"f{id}.txt", "verification_status": verification,
            "grounding_status": grounding, "review_status": review}


def _score(model_level, *findings):
    return score_claim(model_level, [f["id"] for f in findings], {f["id"]: f for f in findings})


def test_two_independent_outlets_allow_high():
    assert _score("high", _ev(1, outlet="a.com"), _ev(2, outlet="b.com"))["confidence"] == "high"


def test_one_outlet_caps_at_medium_however_many_findings():
    result = _score("high", _ev(1), _ev(2), _ev(3))
    assert result["confidence"] == "medium" and result["capped"]
    assert "single outlet" in result["cap_reason"]


def test_no_verified_evidence_is_low():
    result = _score("high", _ev(1, verification="overstated"), _ev(2, outlet="b.com", grounding="not_found"))
    assert result["confidence"] == "low"


def test_flagged_citation_holds_back_from_high():
    result = _score("high", _ev(1), _ev(2, outlet="b.com"), _ev(3, outlet="c.com", verification="overstated"))
    assert result["confidence"] == "medium"
    assert result["basis"]["flagged"] == 1


def test_model_can_go_lower_than_the_ceiling_but_never_higher():
    assert _score("low", _ev(1, outlet="a.com"), _ev(2, outlet="b.com"))["confidence"] == "low"
    assert _score("medium", _ev(1, outlet="a.com"), _ev(2, outlet="b.com"))["confidence"] == "medium"


def test_analyst_confirmation_makes_weak_evidence_count():
    flagged_but_confirmed = _ev(1, verification="overstated", review="confirmed")
    result = _score("medium", flagged_but_confirmed)
    assert result["confidence"] == "medium"
    assert result["basis"]["confirmed"] == 1 and result["basis"]["flagged"] == 0


def test_same_outlet_twice_is_one_source():
    assert _score("high", _ev(1, outlet="a.com"), _ev(2, outlet="a.com"))["basis"]["strong_sources"] == 1


# --- report generation -----------------------------------------------------------------------


def test_generate_stores_report_and_payload_resolves_citations(tmp_path):
    store, config, ids = _store(tmp_path)
    client = FakeClient([{"tool": REPORT_TOOL_NAME, "input": _report_input(ids)}])
    generate_indicator_report(config, store, client, ENTITY, INDICATOR)

    payload = load_report_payload(store, ENTITY, INDICATOR)
    assert payload["state"] == "ready" and not payload["stale"]
    report = payload["report"]
    assert report["bottom_line"]["confidence"] == "high"  # two distinct sources, both verified
    assert report["bottom_line"]["finding_ids"] == ids
    assert report["citation_order"] == ids
    assert report["uncited_ids"] == []
    assert report["tally"] == {"low": 0, "medium": 0, "high": 2}
    assert report["timeline"][0]["date"] == "2026-09-01"
    assert set(payload["evidence"]) == {str(i) for i in ids}
    store.close()


def test_report_citing_an_unknown_finding_is_sent_back(tmp_path):
    store, config, ids = _store(tmp_path)
    client = FakeClient([
        {"tool": REPORT_TOOL_NAME, "input": _report_input(ids + [9999])},
        {"tool": REPORT_TOOL_NAME, "input": _report_input(ids)},
    ])
    generate_indicator_report(config, store, client, ENTITY, INDICATOR)
    assert len(client.calls) == 2  # first answer rejected, second accepted
    assert load_report_payload(store, ENTITY, INDICATOR)["state"] == "ready"
    store.close()


def test_generate_refuses_with_no_findings(tmp_path):
    store, config, _ids = _store(tmp_path, n_docs=1)
    with pytest.raises(ValueError):
        generate_indicator_report(config, store, FakeClient([]), ENTITY, "leadership")
    store.close()


def test_dismissing_a_cited_finding_makes_the_report_stale_and_drops_it(tmp_path):
    store, config, ids = _store(tmp_path)
    generate_indicator_report(config, store, FakeClient([{"tool": REPORT_TOOL_NAME, "input": _report_input(ids)}]), ENTITY, INDICATOR)

    store.set_review(ids[0], "dismissed", "")
    payload = load_report_payload(store, ENTITY, INDICATOR)
    assert payload["stale"]
    assert payload["report"]["bottom_line"]["finding_ids"] == [ids[1]]
    assert str(ids[0]) not in payload["evidence"]
    store.close()


def test_confirming_a_finding_raises_confidence_without_going_stale(tmp_path):
    store, config, ids = _store(tmp_path, n_docs=1, verification=VerificationStatus.OVERSTATED)
    generate_indicator_report(config, store, FakeClient([{"tool": REPORT_TOOL_NAME, "input": _report_input(ids, "medium")}]), ENTITY, INDICATOR)
    assert load_report_payload(store, ENTITY, INDICATOR)["confidence"] == "low"

    store.set_review(ids[0], "confirmed", "")
    payload = load_report_payload(store, ENTITY, INDICATOR)
    assert payload["confidence"] == "medium"
    assert not payload["stale"]
    store.close()


def test_evidence_hash_ignores_confirmation_but_not_redating(tmp_path):
    store, _config, ids = _store(tmp_path)
    before = evidence_hash(gather_evidence(store, ENTITY, INDICATOR))
    store.set_review(ids[0], "confirmed", "")
    assert evidence_hash(gather_evidence(store, ENTITY, INDICATOR)) == before
    store.update_event_date(ids[0], "2026-08")
    assert evidence_hash(gather_evidence(store, ENTITY, INDICATOR)) != before
    store.close()


def test_old_database_gains_event_date_column(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE documents (id INTEGER PRIMARY KEY, filename TEXT, filepath TEXT, title TEXT, char_count INTEGER,
            file_hash TEXT, ingestion_status TEXT, error_message TEXT, ingested_at TEXT);
        CREATE TABLE datapoints (id INTEGER PRIMARY KEY, document_id INTEGER, entity_name TEXT, indicator_name TEXT,
            assessment TEXT, evidence_quote TEXT, grounding_status TEXT, grounding_score REAL,
            verification_status TEXT, verification_note TEXT, model_version TEXT, project_config_hash TEXT, extracted_at TEXT);
        INSERT INTO datapoints (id, document_id, entity_name, indicator_name, assessment, evidence_quote, grounding_status,
            verification_status, model_version, project_config_hash, extracted_at)
            VALUES (1, 1, 'E', 'I', 'a', 'q', 'confirmed', 'supported', 'm', 'h', 't');
    """)
    conn.commit()
    conn.close()
    with TriageStore(db) as store:
        row = store.conn.execute("SELECT event_date FROM datapoints WHERE id = 1").fetchone()
        assert row["event_date"] is None  # legacy finding: not yet dated
        assert store.count_undated_datapoints("E", "I") == 1


# --- HTTP surface -----------------------------------------------------------------------------


def test_report_endpoint_and_overview_badge(tmp_path):
    from triage.webapp.app import create_app

    projects = tmp_path / "web-projects"
    project = projects / "test-project"
    (project / "reports").mkdir(parents=True)
    (project / "project.yaml").write_text((FIXTURE_ROOT / "project.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    store = TriageStore(project / "triage.db")
    store.init_db()
    config = load_project_config(project / "project.yaml")
    doc = load_reports(FIXTURE_ROOT / "reports")[0]
    doc_id = store.insert_document(doc)
    ids = store.insert_datapoints(
        doc_id,
        [Datapoint(entity_name=ENTITY, indicator_name=INDICATOR, assessment="A.", evidence_quote="q",
                   grounding_status=GroundingStatus.CONFIRMED, verification_status=VerificationStatus.SUPPORTED)],
        model_version="test", project_config_hash=config.config_hash(),
    )
    generate_indicator_report(config, store, FakeClient([{"tool": REPORT_TOOL_NAME, "input": _report_input(ids, "medium")}]), ENTITY, INDICATOR)
    store.close()

    http = create_app(projects).test_client()

    body = http.get("/api/projects/test-project/indicators/financial_health/report").get_json()
    assert body["state"] == "ready" and body["indicator"]["name"] == "Financial health"
    assert body["report"]["bottom_line"]["confidence"] == "medium"
    assert json.dumps(body)  # fully serializable

    # An indicator with no findings has no report, and refuses to generate one.
    empty = http.get("/api/projects/test-project/indicators/leadership/report").get_json()
    assert empty["state"] == "none" and empty["finding_count"] == 0
    assert http.post("/api/projects/test-project/indicators/leadership/report").status_code == 400
    assert http.get("/api/projects/test-project/indicators/nope/report").status_code == 404

    cards = {c["slug"]: c for c in http.get("/api/projects/test-project/overview").get_json()["indicators"]}
    assert cards["financial_health"]["report_state"] == "ready"
    assert cards["financial_health"]["report_confidence"] == "medium"
    assert cards["leadership"]["report_state"] == "none"


# --- memo format ----------------------------------------------------------------------------


def test_a_section_may_carry_at_most_four_support_bullets(tmp_path):
    store, config, ids = _store(tmp_path)
    too_many = _report_input(ids)
    too_many["sections"][0]["support"] = [{"text": f"Point {n}.", "finding_ids": ids[:1]} for n in range(5)]
    with pytest.raises(ValueError):
        IndicatorReportResult.model_validate(too_many)

    # ...and the retry loop sends the model back to fix it.
    client = FakeClient([
        {"tool": REPORT_TOOL_NAME, "input": too_many},
        {"tool": REPORT_TOOL_NAME, "input": _report_input(ids)},
    ])
    generate_indicator_report(config, store, client, ENTITY, INDICATOR)
    assert len(client.calls) == 2
    store.close()


def test_paragraph_is_scored_on_its_bullets_but_shows_only_its_own_citations(tmp_path):
    store, config, ids = _store(tmp_path)  # two findings, two different sources
    report = _report_input(ids[:1], "high")  # paragraph itself cites only the first...
    report["sections"][0]["support"] = [{"text": "Second source agrees.", "finding_ids": ids[1:]}]  # ...a bullet cites the second
    generate_indicator_report(config, store, FakeClient([{"tool": REPORT_TOOL_NAME, "input": report}]), ENTITY, INDICATOR)

    payload = load_report_payload(store, ENTITY, INDICATOR)
    section = payload["report"]["sections"][0]
    assert section["claim"]["finding_ids"] == ids[:1]          # displayed beside the paragraph
    assert section["claim"]["basis"]["strong_sources"] == 2     # but scored on paragraph + bullet
    assert section["claim"]["confidence"] == "high"
    assert section["support"][0]["finding_ids"] == ids[1:]
    assert payload["report"]["citation_order"][:2] == ids[:2]   # paragraph's source numbered before the bullet's
    store.close()


def test_report_stored_before_the_memo_format_still_renders(tmp_path):
    store, config, ids = _store(tmp_path)
    claim = {"text": "Funding fell.", "finding_ids": ids, "confidence": "high", "confidence_reason": "r"}
    legacy = {
        "bottom_line": claim,
        "sections": [{"heading": "Funding", "claims": [claim, dict(claim, text="Second.")]}],
        "conflicts": [], "gaps": [], "timeline": [],
    }
    store.set_indicator_report(ENTITY, INDICATOR, json.dumps(legacy), evidence_hash(gather_evidence(store, ENTITY, INDICATOR)), "old")
    sections = load_report_payload(store, ENTITY, INDICATOR)["report"]["sections"]
    assert [s["claim"]["text"] for s in sections] == ["Funding fell.", "Second."]
    assert all(s["support"] == [] for s in sections)
    store.close()
