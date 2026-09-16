"""A real project's database created before verdict_source/source existed must keep
working -- CREATE TABLE IF NOT EXISTS never adds columns to an existing table, so
TriageStore needs to backfill them itself on open."""

import sqlite3

from triage.db.store import TriageStore

_OLD_SCHEMA = """
CREATE TABLE documents (
    id INTEGER PRIMARY KEY, filename TEXT NOT NULL UNIQUE, filepath TEXT NOT NULL,
    title TEXT, file_hash TEXT NOT NULL, char_count INTEGER NOT NULL,
    ingestion_status TEXT NOT NULL, ingested_at TEXT NOT NULL
);
CREATE TABLE relevance_verdicts (
    id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id),
    document_relevant INTEGER NOT NULL, model_version TEXT NOT NULL,
    project_config_hash TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(document_id)
);
CREATE TABLE datapoints (
    id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id),
    entity_name TEXT NOT NULL, indicator_name TEXT NOT NULL, assessment TEXT NOT NULL,
    evidence_quote TEXT NOT NULL, grounding_status TEXT NOT NULL, grounding_score REAL,
    verification_status TEXT NOT NULL DEFAULT 'pending', verification_note TEXT DEFAULT '',
    model_version TEXT NOT NULL, project_config_hash TEXT NOT NULL, extracted_at TEXT NOT NULL
);
CREATE TABLE analyst_review (
    datapoint_id INTEGER PRIMARY KEY REFERENCES datapoints(id),
    status TEXT NOT NULL DEFAULT 'unreviewed', note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""


def _make_pre_existing_db(db_path) -> None:
    """Hand-builds a database in the pre-migration schema -- no verdict_source or
    source columns -- with one document/verdict/datapoint/review row, the way a real
    project created before this change would look on disk."""
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_OLD_SCHEMA)
    conn.execute(
        "INSERT INTO documents VALUES (1, 'a.txt', '/a.txt', NULL, 'h', 10, 'ok', 'now')"
    )
    conn.execute(
        "INSERT INTO relevance_verdicts VALUES (1, 1, 1, 'test', 'hash', 'now')"
    )
    conn.execute(
        "INSERT INTO datapoints VALUES (1, 1, 'Group Alpha', 'financial_health', 'a', 'q', "
        "'confirmed', 1.0, 'supported', '', 'test', 'hash', 'now')"
    )
    conn.execute("INSERT INTO analyst_review VALUES (1, 'confirmed', 'old note', 'now')")
    conn.commit()
    conn.close()


def test_opening_a_pre_migration_database_backfills_new_columns(tmp_path):
    db_path = tmp_path / "triage.db"
    _make_pre_existing_db(db_path)

    store = TriageStore(db_path)

    verdict = store.conn.execute(
        "SELECT verdict_source FROM relevance_verdicts WHERE document_id = 1"
    ).fetchone()
    assert verdict["verdict_source"] == "llm"

    rows = store.datapoints_with_review()
    assert len(rows) == 1
    assert rows[0]["review_status"] == "confirmed"
    assert rows[0]["review_note"] == "old note"
    assert rows[0]["review_source"] == "human"  # backfilled default, pre-existing review is treated as human

    # New writes work immediately too, not just reads.
    store.apply_auto_triage()  # the one existing datapoint is already confirmed, so this is a no-op
    store.close()


def test_opening_a_pre_migration_database_creates_the_search_runs_table(tmp_path):
    """search_runs didn't exist at all in the pre-migration schema -- a whole new
    table, not just a missing column -- so this exercises the executescript(_SCHEMA)
    half of _migrate(), not just _add_column_if_missing."""
    db_path = tmp_path / "triage.db"
    _make_pre_existing_db(db_path)

    store = TriageStore(db_path)
    assert store.list_search_runs() == []  # table exists and is queryable, just empty
    run_id = store.start_search_run("Group Alpha", {"time_range": "week"}, ["financial_health"])
    store.complete_search_run(run_id, fetched=5, written=3, skipped_empty=2)
    runs = store.list_search_runs()
    assert len(runs) == 1
    assert runs[0]["status"] == "done"
    store.close()


def test_migration_is_idempotent_across_repeated_opens(tmp_path):
    db_path = tmp_path / "triage.db"
    _make_pre_existing_db(db_path)

    TriageStore(db_path).close()
    store = TriageStore(db_path)  # second open must not error on an already-migrated db
    rows = store.datapoints_with_review()
    assert rows[0]["review_source"] == "human"
    store.close()


def test_brand_new_database_already_has_new_columns_via_init_db(tmp_path):
    store = TriageStore(tmp_path / "triage.db")
    store.init_db()
    columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(relevance_verdicts)")}
    assert "verdict_source" in columns
    columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(analyst_review)")}
    assert "source" in columns
    store.close()
