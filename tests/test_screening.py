"""Screening: what happened to each retrieved report, the analyst override, re-asking the
model about specific reports, and the pre-filter being opt-in."""

from pathlib import Path

import pytest

from tests.fake_anthropic import FakeClient
from triage import screening
from triage.config import ProjectConfig, load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.ingestion.loader import load_reports
from triage.llm.prompts import EXTRACTION_TOOL_NAME, RELEVANCE_TOOL_NAME
from triage.pipeline.extraction import run_extraction_pass
from triage.pipeline.relevance import run_relevance_pass
from triage.schema import Datapoint, RelevanceResult

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "sample_project"
CONFIG = load_project_config(FIXTURE_ROOT / "project.yaml")   # keyword_prefilter: true (opt-in)

ARTICLES = {
    "used.txt": "Group Alpha lost access to two of its primary funding channels this quarter.",
    "rejected.txt": "A conference was held in the capital. Group Alpha was mentioned once in passing.",
    "skipped.txt": "The city council debated a new parking ordinance for the downtown district.",
    "unjudged.txt": "Group Alpha's spokesperson declined to comment on the reports.",
    "stale.txt": "Group Alpha named a new treasurer after last month's reshuffle.",
    "empty.txt": "",
}


def _relevance(relevant: bool, *, mentioned: bool = True, touched=("financial_health",), reason="r"):
    return RelevanceResult.model_validate({
        "document_relevant": relevant,
        "entities": [
            {"entity_name": "Group Alpha", "mentioned": mentioned,
             "indicators_touched": list(touched) if relevant else [], "reason": reason},
            {"entity_name": "Group Beta", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"},
        ],
    })


@pytest.fixture
def store(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    for name, text in ARTICLES.items():
        (reports / name).write_text(text, encoding="utf-8")

    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    ids = {}
    for doc in load_reports(reports):
        ids[doc.filename] = store.insert_document(doc)
    store.ids = ids
    store.reports_dir = reports

    def verdict(name, result, **kw):
        doc = next(d for d in load_reports(reports) if d.filename == name)
        store.insert_relevance_verdict(
            ids[name], result, model_version="test",
            project_config_hash=kw.get("config_hash", CONFIG.config_hash()),
            entity_scan_hits=scan_for_entities(doc.text, CONFIG),
        )

    verdict("used.txt", _relevance(True))
    store.insert_datapoints(
        ids["used.txt"],
        [Datapoint(entity_name="Group Alpha", indicator_name="financial_health", assessment="Lost funding.",
                   evidence_quote="lost access to two of its primary funding channels")],
        model_version="test", project_config_hash=CONFIG.config_hash(),
    )
    verdict("rejected.txt", _relevance(False, mentioned=True, reason="Mentioned only in passing."))
    store.insert_relevance_verdict_fastpath(
        ids["skipped.txt"], scan_for_entities(ARTICLES["skipped.txt"], CONFIG), project_config_hash=CONFIG.config_hash()
    )
    # unjudged.txt: deliberately no verdict
    verdict("stale.txt", _relevance(True), config_hash="an-older-indicator-list")
    return store


def _classified(store):
    rows = {r["filename"]: r for r in store.screening_rows()}
    return {name: screening.classify(row, CONFIG.config_hash()) for name, row in rows.items()}


# --- classification -----------------------------------------------------------------------


def test_every_kind_of_report_is_classified(store):
    got = {name: c["outcome"] for name, c in _classified(store).items()}

    assert got == {
        "used.txt": screening.USED,
        "rejected.txt": screening.NOT_RELEVANT,
        "skipped.txt": screening.SKIPPED,
        "unjudged.txt": screening.UNJUDGED,
        "stale.txt": screening.NO_FINDINGS,   # judged relevant, but no findings were extracted
        "empty.txt": screening.UNREADABLE,
    }


def test_a_verdict_made_against_older_indicators_is_marked_stale(store):
    classified = _classified(store)

    assert classified["stale.txt"]["stale"] is True
    assert classified["used.txt"]["stale"] is False
    # Only model verdicts can be stale; a keyword skip never looked at the indicators.
    assert classified["skipped.txt"]["stale"] is False


def test_funnel_counts_every_outcome_and_the_total(store):
    counts = screening.funnel([c["outcome"] for c in _classified(store).values()])

    assert counts["total"] == 6
    assert counts == {
        screening.SKIPPED: 1, screening.NOT_RELEVANT: 1, screening.UNJUDGED: 1,
        screening.UNREADABLE: 1, screening.NO_FINDINGS: 1, screening.USED: 1, "total": 6,
    }


def test_which_recheck_applies_to_which_outcome():
    assert screening.allowed_action(screening.SKIPPED) == screening.ASK_MODEL
    assert screening.allowed_action(screening.UNJUDGED) == screening.ASK_MODEL
    assert screening.allowed_action(screening.NOT_RELEVANT) == screening.INCLUDE
    for outcome in (screening.USED, screening.NO_FINDINGS, screening.UNREADABLE):
        assert screening.allowed_action(outcome) is None


def test_screening_rows_carry_finding_counts_and_the_models_reasoning(store):
    rows = {r["filename"]: r for r in store.screening_rows()}
    assert rows["used.txt"]["finding_count"] == 1
    assert rows["used.txt"]["finding_indicators"] == "financial_health"
    assert rows["rejected.txt"]["finding_count"] == 0

    mentions = store.relevance_mentions_by_document()
    alpha = next(m for m in mentions[store.ids["rejected.txt"]] if m["entity"] == "Group Alpha")
    assert alpha == {"entity": "Group Alpha", "mentioned": True, "indicators_touched": [],
                     "reason": "Mentioned only in passing.", "scan_disagreement": False}
    used_alpha = next(m for m in mentions[store.ids["used.txt"]] if m["entity"] == "Group Alpha")
    assert used_alpha["indicators_touched"] == ["financial_health"]
    assert store.ids["unjudged.txt"] not in mentions


# --- analyst override -----------------------------------------------------------------------


def test_override_flips_relevance_but_keeps_the_models_own_record(store):
    doc_id = store.ids["rejected.txt"]

    assert store.override_relevance([doc_id]) == 1

    verdict = store.conn.execute("SELECT * FROM relevance_verdicts WHERE document_id = ?", (doc_id,)).fetchone()
    assert verdict["document_relevant"] == 1
    assert verdict["verdict_source"] == "analyst_override"
    assert verdict["prior_source"] == "llm"
    assert verdict["overridden_at"]
    # What the model said is untouched, so its reasoning stays visible.
    alpha = next(m for m in store.relevance_mentions_by_document()[doc_id] if m["entity"] == "Group Alpha")
    assert alpha["reason"] == "Mentioned only in passing."
    assert alpha["indicators_touched"] == []
    assert screening.classify(
        next(r for r in store.screening_rows() if r["document_id"] == doc_id), CONFIG.config_hash()
    )["included_by_analyst"] is True


def test_override_is_idempotent_and_ignores_reports_without_a_verdict(store):
    doc_id = store.ids["rejected.txt"]
    assert store.override_relevance([doc_id]) == 1
    first = store.conn.execute("SELECT prior_source, overridden_at FROM relevance_verdicts WHERE document_id = ?", (doc_id,)).fetchone()

    assert store.override_relevance([doc_id, store.ids["unjudged.txt"]]) == 0

    again = store.conn.execute("SELECT prior_source, overridden_at FROM relevance_verdicts WHERE document_id = ?", (doc_id,)).fetchone()
    assert tuple(again) == tuple(first)   # the original 'prior' isn't overwritten with 'analyst_override'


def test_an_override_lets_extraction_run_on_a_report_the_model_said_did_not_mention_the_entity(store):
    # The model's rows say Group Alpha was NOT mentioned; without an override extraction
    # has no entities to look for and would skip the report entirely.
    doc_id = store.ids["skipped.txt"]
    store.insert_relevance_verdict(
        doc_id, _relevance(False, mentioned=False), model_version="test",
        project_config_hash=CONFIG.config_hash(), entity_scan_hits=scan_for_entities("", CONFIG),
    )
    assert store.relevant_entities_for(doc_id) == []

    store.override_relevance([doc_id])
    assert sorted(store.relevant_entities_for(doc_id)) == ["Group Alpha", "Group Beta"]

    # stale.txt is also relevant with no findings yet, so extraction makes two calls.
    client = FakeClient([{"tool": EXTRACTION_TOOL_NAME, "input": {"datapoints": []}}] * 2)
    summary = run_extraction_pass(CONFIG, store, client, max_concurrency=1)

    assert summary.processed == 2
    sent = [str(call["messages"]) for call in client.calls]
    assert any("skipped.txt" in message for message in sent)   # the overridden report was actually asked about


# --- asking the model about specific reports ------------------------------------------------


def test_asking_the_model_about_a_skipped_report_replaces_the_skip_with_a_real_verdict(store):
    doc_id = store.ids["skipped.txt"]
    client = FakeClient([{"tool": RELEVANCE_TOOL_NAME, "input": _relevance(False, mentioned=False, reason="Unrelated.").model_dump()}])

    summary = run_relevance_pass(CONFIG, store, client, document_ids=[doc_id], max_concurrency=1)

    assert summary.processed == 1 and len(client.calls) == 1
    verdict = store.conn.execute("SELECT verdict_source FROM relevance_verdicts WHERE document_id = ?", (doc_id,)).fetchone()
    assert verdict["verdict_source"] == "llm"   # not skipped again, even though CONFIG turns the pre-filter on


def test_document_ids_judges_only_those_reports_even_if_they_already_have_verdicts(store):
    used_id = store.ids["used.txt"]
    client = FakeClient([{"tool": RELEVANCE_TOOL_NAME, "input": _relevance(True).model_dump()}])

    run_relevance_pass(CONFIG, store, client, document_ids=[used_id], max_concurrency=1)

    assert len(client.calls) == 1   # not the 5 other readable reports


# --- the pre-filter is opt-in ----------------------------------------------------------------


def _unmatched_doc_store(tmp_path):
    reports = tmp_path / "r"
    reports.mkdir()
    (reports / "offtopic.txt").write_text(ARTICLES["skipped.txt"], encoding="utf-8")
    store = TriageStore(tmp_path / "t.db")
    store.init_db()
    for doc in load_reports(reports):
        store.insert_document(doc)
    return store


def test_by_default_a_report_without_the_entity_name_still_goes_to_the_model(tmp_path):
    config = ProjectConfig(
        name="x", entities=[{"name": "Group Alpha", "aliases": ["Alpha Front"]}],
        indicators=[{"name": "financial_health", "description": "d"}],
    )
    assert config.keyword_prefilter is False
    store = _unmatched_doc_store(tmp_path)
    client = FakeClient([{"tool": RELEVANCE_TOOL_NAME, "input": {
        "document_relevant": False,
        "entities": [{"entity_name": "Group Alpha", "mentioned": False, "indicators_touched": [], "reason": "off-topic"}],
    }}])

    run_relevance_pass(config, store, client, max_concurrency=1)

    assert len(client.calls) == 1
    row = store.conn.execute("SELECT verdict_source FROM relevance_verdicts").fetchone()
    assert row["verdict_source"] == "llm"


def test_when_enabled_the_prefilter_skips_the_call(tmp_path):
    config = ProjectConfig(
        name="x", entities=[{"name": "Group Alpha", "aliases": []}],
        indicators=[{"name": "financial_health", "description": "d"}], keyword_prefilter=True,
    )
    store = _unmatched_doc_store(tmp_path)
    client = FakeClient([])   # any model call would raise

    run_relevance_pass(config, store, client, max_concurrency=1)

    assert client.calls == []
    assert store.conn.execute("SELECT verdict_source FROM relevance_verdicts").fetchone()["verdict_source"] == "scan_fastpath"
