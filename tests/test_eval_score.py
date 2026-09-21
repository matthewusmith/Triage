"""Accuracy scoring: the Wilson interval, the bucket/flag arithmetic, which reviews the
store counts as ground truth (human only -- never the pipeline's own auto-triage), and
the `triage score` CLI."""

import csv
import io
import json

import pytest

from tests.test_store_findings import _seed_many_datapoints
from triage.cli import main
from triage.db.store import TriageStore
from triage.eval.report import collect_and_score, discover_project_dbs, render_csv, render_json, render_table
from triage.eval.score import Rate, score_findings, wilson_interval

ZERO_COUNTS = {"total": 0, "human_labeled": 0, "auto_rule": 0, "unlabeled": 0}


def _row(verification, decision, grounding="confirmed", indicator="financial_health"):
    return {
        "verification_status": verification, "decision": decision,
        "grounding_status": grounding, "indicator_name": indicator,
    }


# --- pure scoring ---------------------------------------------------------------------


def test_wilson_interval_matches_known_values():
    assert wilson_interval(0, 0) is None

    lo, hi = wilson_interval(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)

    # Extreme rates stay inside [0, 1] and are not degenerate zero-width intervals.
    lo, hi = wilson_interval(10, 10)
    assert hi == pytest.approx(1.0) and lo == pytest.approx(0.7225, abs=1e-3)
    lo, hi = wilson_interval(0, 10)
    assert lo == pytest.approx(0.0) and hi == pytest.approx(0.2775, abs=1e-3)


def test_empty_rate_has_no_value_rather_than_zero_percent():
    rate = Rate(0, 0)
    assert rate.value is None and rate.interval is None


def test_buckets_and_flag_metrics_on_a_hand_computed_set():
    rows = [
        _row("supported", "confirmed"), _row("supported", "confirmed"), _row("supported", "confirmed"),
        _row("supported", "dismissed"),
        _row("overstated", "dismissed"), _row("overstated", "dismissed"), _row("overstated", "confirmed"),
        _row("unsupported", "dismissed"),
        _row("pending", "dismissed"),  # never verified, but the analyst rejected it
    ]
    report = score_findings(rows, ZERO_COUNTS)

    assert (report.confirmed, report.dismissed, report.labeled) == (4, 5, 9)

    supported = report.by_verification["supported"]
    assert (supported.confirmed, supported.dismissed) == (3, 1)
    assert supported.confirm_rate.value == pytest.approx(0.75)

    # Flagged = overstated + unsupported = 4 findings, 3 of them dismissed.
    assert (report.flag_precision.k, report.flag_precision.n) == (3, 4)
    # 5 findings were dismissed in all; the pipeline had flagged 3 of them. The
    # unverified ("pending") dismissal counts against recall -- it was missed.
    assert (report.flag_recall.k, report.flag_recall.n) == (3, 5)


def test_buckets_split_by_grounding_and_indicator():
    rows = [
        _row("supported", "confirmed", grounding="confirmed", indicator="leadership"),
        _row("supported", "dismissed", grounding="fuzzy_match", indicator="leadership"),
        _row("supported", "confirmed", grounding="confirmed", indicator="territory"),
    ]
    report = score_findings(rows, ZERO_COUNTS)

    assert report.by_grounding["fuzzy_match"].dismissed == 1
    assert report.by_grounding["confirmed"].confirmed == 2
    assert report.by_indicator["leadership"].labeled == 2
    assert report.by_indicator["territory"].labeled == 1


def test_scoring_refuses_a_row_that_is_not_a_human_decision():
    with pytest.raises(ValueError):
        score_findings([_row("supported", "unreviewed")], ZERO_COUNTS)


def test_no_labels_yields_an_empty_report_not_a_crash():
    report = score_findings([], ZERO_COUNTS)
    assert report.labeled == 0
    assert report.flag_precision.value is None and report.flag_recall.value is None


# --- what counts as ground truth ------------------------------------------------------


def _seed_mixed_reviews(tmp_path):
    """ids[4]: human-confirmed (from the seed). ids[0], ids[1]: auto-confirmed by the
    real apply_auto_triage. ids[2]: human-dismissed. ids[3]: touched then reset to
    'unreviewed'."""
    store, ids = _seed_many_datapoints(tmp_path)
    assert store.apply_auto_triage() == 2
    store.set_review(ids[2], "dismissed", "overreaches", source="human")
    store.set_review(ids[3], "unreviewed", "", source="human")
    return store, ids


def test_only_human_confirm_or_dismiss_decisions_are_ground_truth(tmp_path):
    store, ids = _seed_mixed_reviews(tmp_path)
    with store:
        labeled = {r["id"]: (r["decision"], r["verification_status"]) for r in store.human_labeled_findings()}

    assert labeled == {ids[2]: ("dismissed", "overstated"), ids[4]: ("confirmed", "supported")}


def test_label_counts_separate_human_auto_and_unlabeled(tmp_path):
    store, _ids = _seed_mixed_reviews(tmp_path)
    with store:
        assert store.review_label_counts() == {"total": 5, "human_labeled": 2, "auto_rule": 2, "unlabeled": 1}


def test_a_human_overriding_an_auto_confirmation_becomes_a_real_label(tmp_path):
    # Opening an auto-confirmed row and deciding by hand flips its source back to
    # 'human' (see set_review) -- that decision *is* independent signal, unlike the
    # auto-confirmation it replaced.
    store, ids = _seed_mixed_reviews(tmp_path)
    store.set_review(ids[0], "dismissed", "actually wrong", source="human")
    with store:
        decisions = {r["id"]: r["decision"] for r in store.human_labeled_findings()}
        assert decisions[ids[0]] == "dismissed"
        assert store.review_label_counts()["auto_rule"] == 1


# --- collecting, rendering, CLI -------------------------------------------------------


def _project_with_reviews(root, name):
    project = root / name
    project.mkdir()
    (project / "project.yaml").write_text("name: x\n", encoding="utf-8")
    store, _ids = _seed_mixed_reviews(project)
    store.close()
    return project


def test_all_projects_are_pooled_and_non_projects_are_skipped(tmp_path):
    _project_with_reviews(tmp_path, "alpha")
    _project_with_reviews(tmp_path, "beta")
    (tmp_path / "stray-folder").mkdir()  # no project.yaml / triage.db

    db_paths = discover_project_dbs(tmp_path)
    assert [p.parent.name for p in db_paths] == ["alpha", "beta"]

    report = collect_and_score(db_paths)
    assert report.counts == {"total": 10, "human_labeled": 4, "auto_rule": 4, "unlabeled": 2}
    assert (report.confirmed, report.dismissed) == (2, 2)


def test_renderers_agree_and_always_carry_the_caveats(tmp_path):
    _project_with_reviews(tmp_path, "alpha")
    report = collect_and_score(discover_project_dbs(tmp_path))

    table = render_table(report, 1)
    assert "2 human-labeled (1 confirmed, 1 dismissed)" in table
    assert "2 auto-confirmed (excluded)" in table
    assert "1 unlabeled" in table
    assert "Read with care" in table and "anchoring" in table

    data = json.loads(render_json(report, 1))
    assert data["labeled"] == 2 and data["by_verification"]["overstated"]["dismissed"] == 1
    assert data["caveats"]

    rows = list(csv.DictReader(io.StringIO(render_csv(report, 1))))
    supported = next(r for r in rows if r["dimension"] == "verification" and r["bucket"] == "supported")
    assert supported["labeled"] == "1" and supported["confirmed"] == "1"


def test_empty_database_says_there_is_nothing_to_score(tmp_path):
    project = tmp_path / "fresh"
    project.mkdir()
    with TriageStore(project / "triage.db") as store:
        store.init_db()

    table = render_table(collect_and_score([project / "triage.db"]), 1)
    assert "No human-labeled findings yet" in table
    assert "Read with care" in table


def test_cli_score_reports_for_one_project(tmp_path, capsys):
    project = _project_with_reviews(tmp_path, "alpha")

    assert main(["score", "--project", str(project)]) == 0
    assert "2 auto-confirmed (excluded)" in capsys.readouterr().out

    assert main(["score", "--project", str(project), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["labeled"] == 2


def test_cli_score_on_a_mistyped_path_fails_without_creating_a_database(tmp_path, capsys):
    missing = tmp_path / "no-such-project"
    missing.mkdir()  # the directory exists, but has no triage.db in it

    assert main(["score", "--project", str(missing)]) == 2
    assert "No database" in capsys.readouterr().err
    assert not (missing / "triage.db").exists()


def test_cli_score_all_projects_needs_a_real_directory_with_projects(tmp_path, capsys):
    assert main(["score", "--all-projects", str(tmp_path / "nope")]) == 2
    assert main(["score", "--all-projects", str(tmp_path)]) == 2  # exists, but holds no projects
    assert "No projects" in capsys.readouterr().err
