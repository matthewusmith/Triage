"""The coverage check: flags exclusions that look wrong, and stays quiet about ones that don't."""

from pathlib import Path

from triage import coverage
from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.entity_scan import scan_for_entities
from triage.ingestion.loader import load_reports
from triage.webapp.app import create_app

ENTITY, ALIASES = "Lebanese Hezbollah", ["Hizballah"]


def _funnel(total, **counts):
    out = {k: 0 for k in ("skipped", "not_relevant", "unjudged", "unreadable", "no_findings", "used")}
    out.update(counts)
    out["total"] = total
    return out


def _skipped(n, text="Israeli strikes hit a village. Hezbollah said it would respond. Hezbollah fighters were seen."):
    return [{"document_id": i, "title": f"Skipped {i}", "outcome": "skipped", "text": text} for i in range(1, n + 1)]


# --- alias suggestion ----------------------------------------------------------------------


def test_suggests_the_distinctive_word_the_reports_actually_use():
    texts = ["Hezbollah attacked. Hezbollah also said Lebanese officials agreed."] * 3
    got = coverage.suggest_alias(ENTITY, ALIASES, texts)
    assert got["alias"] == "Hezbollah"          # not "Lebanese", which is used far less
    assert (got["min"], got["max"], got["total"]) == (2, 2, 6)


def test_never_suggests_a_word_that_is_just_generic():
    assert coverage.suggest_alias("Islamic State", [], ["The Islamic State claimed the attack in the state."] * 3) is None
    assert coverage.suggest_alias("Sinaloa Cartel", [], ["A cartel was blamed. The cartel denied it."] * 3) is None


def test_no_suggestion_when_the_entitys_name_is_a_single_word_or_already_known():
    assert coverage.suggest_alias("Huthis", [], ["Huthis"] * 3) is None
    assert coverage.suggest_alias("Lebanese Hezbollah", ["Hezbollah"], ["Hezbollah"] * 3) is None


def test_the_word_must_appear_in_at_least_half_the_reports():
    texts = ["Hezbollah"] + ["nothing relevant here"] * 4
    assert coverage.suggest_alias(ENTITY, ALIASES, texts) is None


# --- the notes -----------------------------------------------------------------------------


def test_most_reports_skipped_over_a_name_variant_is_a_warning_with_a_fix():
    notes = coverage.build_notes(ENTITY, ALIASES, _funnel(10, skipped=8, used=2), _skipped(8))
    [note] = notes
    assert note["kind"] == "skipped" and note["severity"] == "warn"
    assert note["alias"] == "Hezbollah" and note["action"] == "ask_model"
    assert note["document_ids"] == list(range(1, 9))
    assert "8 of 10" in note["text"] and "Hezbollah" in note["detail"]


def test_a_stray_skipped_report_is_not_worth_a_warning():
    # 1 of 9, and it doesn't use any word that would explain the skip
    notes = coverage.build_notes("Islamic State", [], _funnel(9, skipped=1, used=8), _skipped(1, text="A parking ordinance."))
    assert notes == []


def test_one_skipped_report_that_uses_the_suggested_alias_heavily_is_a_warning():
    notes = coverage.build_notes(ENTITY, ALIASES, _funnel(10, skipped=1, used=9), _skipped(1, text="Hezbollah " * 6))
    assert [n["kind"] for n in notes] == ["skipped"]


def test_excluded_reports_that_name_the_entity_often_are_listed_for_a_second_look():
    excluded = [
        {"document_id": 1, "title": "Long piece", "outcome": "not_relevant", "text": "Lebanese Hezbollah " * 7},
        {"document_id": 2, "title": "Passing mention", "outcome": "not_relevant", "text": "Lebanese Hezbollah once."},
    ]
    [note] = coverage.build_notes(ENTITY, ALIASES, _funnel(5, not_relevant=2, used=3), excluded)
    assert note["kind"] == "second_look" and note["severity"] == "info"
    assert [i["document_id"] for i in note["items"]] == [1]
    assert note["items"][0]["mentions"] == 7


def test_unjudged_and_unreadable_reports_are_reported():
    excluded = [
        {"document_id": 1, "title": "a", "outcome": "unjudged", "text": ""},
        {"document_id": 2, "title": "b", "outcome": "unreadable", "text": ""},
    ]
    kinds = {n["kind"]: n for n in coverage.build_notes(ENTITY, ALIASES, _funnel(4, unjudged=1, unreadable=1, used=2), excluded)}
    assert kinds["unjudged"]["action"] == "ask_model" and kinds["unreadable"]["action"] is None


def test_a_healthy_project_has_no_notes():
    assert coverage.build_notes(ENTITY, ALIASES, _funnel(8, used=8), []) == []


# --- the endpoint --------------------------------------------------------------------------

PROJECT_YAML = """
name: Test
entities:
  - name: Lebanese Hezbollah
    aliases: [Hizballah]
indicators:
  - name: violence
    description: Violent acts.
model: {name: claude-sonnet-5, base_max_tokens: 4096}
keyword_prefilter: true
"""


def test_coverage_endpoint_flags_reports_skipped_over_the_name(tmp_path):
    projects = tmp_path / "web-projects"
    project = projects / "lh"
    (project / "reports").mkdir(parents=True)
    (project / "project.yaml").write_text(PROJECT_YAML, encoding="utf-8")
    for i in range(4):
        (project / "reports" / f"r{i}.txt").write_text(
            f"Source: https://x{i}.com/s\nTitle: Story {i}\nPublished: Mon, 28 Sep 2026 09:00:00 GMT\n\n"
            + "Hezbollah said it would respond to the strikes. " * 4, encoding="utf-8")
    config = load_project_config(project / "project.yaml")
    with TriageStore(project / "triage.db") as store:
        store.init_db()
        for doc in load_reports(project / "reports"):
            doc_id = store.insert_document(doc)
            store.insert_relevance_verdict_fastpath(
                doc_id, scan_for_entities(doc.text, config), project_config_hash=config.config_hash())

    body = create_app(projects).test_client().get("/api/projects/lh/coverage").get_json()
    assert body["funnel"]["skipped"] == 4 and body["funnel"]["total"] == 4
    assert body["entity"]["name"] == "Lebanese Hezbollah"
    [note] = body["notes"]
    assert note["kind"] == "skipped" and note["alias"] == "Hezbollah" and len(note["document_ids"]) == 4
    assert "said it would respond" not in str(body)         # report text is read server-side, never returned
