"""Store-level tests for the search-run log (TriageStore.start_search_run /
complete_search_run / fail_search_run / list_search_runs) -- pure audit metadata for
the sidebar's per-entity search history, independent of documents/datapoints."""

from pathlib import Path

from triage.db.store import TriageStore


def test_start_and_complete_search_run_round_trips_all_fields(tmp_path):
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()

    run_id = store.start_search_run(
        "Group Alpha", {"time_range": "week"}, ["financial_health", "leadership"]
    )
    row = store.list_search_runs()[0]
    assert row["id"] == run_id
    assert row["entity_name"] == "Group Alpha"
    assert row["time_range"] == "week"
    assert row["start_date"] is None
    assert row["end_date"] is None
    assert row["indicator_names"] == "financial_health,leadership"
    assert row["status"] == "running"
    assert row["completed_at"] is None

    store.complete_search_run(run_id, fetched=10, written=7, skipped_empty=3)
    row = store.list_search_runs()[0]
    assert row["status"] == "done"
    assert row["fetched_count"] == 10
    assert row["written_count"] == 7
    assert row["skipped_empty_count"] == 3
    assert row["completed_at"] is not None

    store.close()


def test_start_search_run_with_custom_date_range(tmp_path):
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()

    run_id = store.start_search_run(
        "Group Alpha", {"start_date": "2026-09-01", "end_date": "2026-09-07"}, ["financial_health"]
    )
    row = store.list_search_runs()[0]
    assert row["time_range"] is None
    assert row["start_date"] == "2026-09-01"
    assert row["end_date"] == "2026-09-07"

    store.close()


def test_fail_search_run_records_error_and_leaves_counts_null(tmp_path):
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()

    run_id = store.start_search_run("Group Alpha", {"time_range": "month"}, ["financial_health"])
    store.fail_search_run(run_id, "TAVILY_API_KEY not set")

    row = store.list_search_runs()[0]
    assert row["status"] == "error"
    assert row["error_message"] == "TAVILY_API_KEY not set"
    assert row["fetched_count"] is None
    assert row["completed_at"] is not None

    store.close()


def test_list_search_runs_orders_newest_first_and_filters_by_entity(tmp_path):
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()

    id_a1 = store.start_search_run("Group Alpha", {"time_range": "week"}, ["financial_health"])
    id_b1 = store.start_search_run("Group Beta", {"time_range": "week"}, ["financial_health"])
    id_a2 = store.start_search_run("Group Alpha", {"time_range": "month"}, ["financial_health"])

    all_runs = store.list_search_runs()
    assert [r["id"] for r in all_runs] == [id_a2, id_b1, id_a1]

    alpha_runs = store.list_search_runs(entity_name="Group Alpha")
    assert [r["id"] for r in alpha_runs] == [id_a2, id_a1]

    store.close()
