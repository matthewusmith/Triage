"""SQLite datastore for a triage project.

One file per researcher project (`triage.db`), created by `triage ingest`. Schema is
deliberately simple: entity_name/indicator_name are plain TEXT, not constrained by a
fixed enum at the DB level, so the same schema works for a 2-indicator project and a
20-indicator project without migration.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from triage.entity_scan import EntityScanHit, disagreement
from triage.ingestion.loader import Document
from triage.schema import Datapoint, RelevanceResult, VerificationStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    filename TEXT NOT NULL UNIQUE,
    filepath TEXT NOT NULL,
    title TEXT,
    file_hash TEXT NOT NULL,
    char_count INTEGER NOT NULL,
    ingestion_status TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS relevance_verdicts (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    document_relevant INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    project_config_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(document_id)
);

CREATE TABLE IF NOT EXISTS relevance_entity_mentions (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    entity_name TEXT NOT NULL,
    mentioned INTEGER NOT NULL,
    indicators_touched TEXT,
    reason TEXT,
    scan_llm_disagreement INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_rem_entity ON relevance_entity_mentions(entity_name);
CREATE INDEX IF NOT EXISTS idx_rem_document ON relevance_entity_mentions(document_id);

CREATE TABLE IF NOT EXISTS datapoints (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    entity_name TEXT NOT NULL,
    indicator_name TEXT NOT NULL,
    assessment TEXT NOT NULL,
    evidence_quote TEXT NOT NULL,
    grounding_status TEXT NOT NULL,
    grounding_score REAL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    verification_note TEXT DEFAULT '',
    model_version TEXT NOT NULL,
    project_config_hash TEXT NOT NULL,
    extracted_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dp_entity_indicator ON datapoints(entity_name, indicator_name);
CREATE INDEX IF NOT EXISTS idx_dp_document ON datapoints(document_id);

CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY,
    document_id INTEGER REFERENCES documents(id),
    stage TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_read_input_tokens INTEGER,
    cache_creation_input_tokens INTEGER,
    created_at TEXT NOT NULL
);

-- Analyst-created state (confirm/dismiss/notes), distinct from the pipeline's own
-- verification_status -- this is the researcher's own read, layered on top.
CREATE TABLE IF NOT EXISTS analyst_review (
    datapoint_id INTEGER PRIMARY KEY REFERENCES datapoints(id),
    status TEXT NOT NULL DEFAULT 'unreviewed',
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

-- Cached roll-up sentence per (entity, indicator), regenerated only when that pair's
-- set of datapoint ids changes (see triage.pipeline.summarization).
CREATE TABLE IF NOT EXISTS indicator_summaries (
    entity_name TEXT NOT NULL,
    indicator_name TEXT NOT NULL,
    summary TEXT NOT NULL,
    datapoint_ids_hash TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    PRIMARY KEY (entity_name, indicator_name)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TriageStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "TriageStore":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def init_db(self) -> None:
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    # --- documents -------------------------------------------------------------

    def insert_document(self, doc: Document) -> int:
        row = self.conn.execute(
            "SELECT id, file_hash FROM documents WHERE filename = ?", (doc.filename,)
        ).fetchone()
        if row is not None:
            if row["file_hash"] == doc.file_hash:
                return row["id"]
            # File on disk changed since last ingest -- refresh metadata. Downstream
            # passes are keyed off document_id and check for existing rows themselves,
            # so a changed file's stale relevance/datapoints simply won't be
            # overwritten until the researcher reruns with --force.
            self.conn.execute(
                """UPDATE documents SET filepath=?, title=?, file_hash=?, char_count=?,
                   ingestion_status=?, ingested_at=? WHERE id=?""",
                (
                    str(doc.filepath), doc.title, doc.file_hash, doc.char_count,
                    doc.ingestion_status, _now(), row["id"],
                ),
            )
            self.conn.commit()
            return row["id"]

        cur = self.conn.execute(
            """INSERT INTO documents (filename, filepath, title, file_hash, char_count,
               ingestion_status, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                doc.filename, str(doc.filepath), doc.title, doc.file_hash, doc.char_count,
                doc.ingestion_status, _now(),
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_document(self, document_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()

    def all_documents(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM documents ORDER BY filename").fetchall()

    def documents_needing_relevance(self, limit: int | None = None) -> list[sqlite3.Row]:
        query = """
            SELECT d.* FROM documents d
            LEFT JOIN relevance_verdicts rv ON rv.document_id = d.id
            WHERE d.ingestion_status = 'ok' AND rv.id IS NULL
            ORDER BY d.filename
        """
        rows = self.conn.execute(query).fetchall()
        return rows[:limit] if limit else rows

    def documents_needing_extraction(self, limit: int | None = None) -> list[sqlite3.Row]:
        query = """
            SELECT d.* FROM documents d
            JOIN relevance_verdicts rv ON rv.document_id = d.id
            LEFT JOIN datapoints dp ON dp.document_id = d.id
            WHERE rv.document_relevant = 1 AND dp.id IS NULL
            ORDER BY d.filename
        """
        rows = self.conn.execute(query).fetchall()
        return rows[:limit] if limit else rows

    def documents_needing_verification(self, limit: int | None = None) -> list[sqlite3.Row]:
        query = """
            SELECT DISTINCT d.* FROM documents d
            JOIN datapoints dp ON dp.document_id = d.id
            WHERE dp.verification_status = 'pending'
            ORDER BY d.filename
        """
        rows = self.conn.execute(query).fetchall()
        return rows[:limit] if limit else rows

    # --- relevance ---------------------------------------------------------------

    def insert_relevance_verdict(
        self,
        document_id: int,
        result: RelevanceResult,
        *,
        model_version: str,
        project_config_hash: str,
        entity_scan_hits: dict[str, EntityScanHit],
    ) -> None:
        self.conn.execute("DELETE FROM relevance_verdicts WHERE document_id = ?", (document_id,))
        self.conn.execute("DELETE FROM relevance_entity_mentions WHERE document_id = ?", (document_id,))
        self.conn.execute(
            """INSERT INTO relevance_verdicts
               (document_id, document_relevant, model_version, project_config_hash, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (document_id, int(result.document_relevant), model_version, project_config_hash, _now()),
        )
        for mention in result.entities:
            scan_hit = entity_scan_hits.get(mention.entity_name)
            disagree = disagreement(scan_hit, mention.mentioned) if scan_hit else False
            self.conn.execute(
                """INSERT INTO relevance_entity_mentions
                   (document_id, entity_name, mentioned, indicators_touched, reason, scan_llm_disagreement)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    document_id, mention.entity_name, int(mention.mentioned),
                    ",".join(mention.indicators_touched), mention.reason, int(disagree),
                ),
            )
        self.conn.commit()

    def relevant_entities_for(self, document_id: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT entity_name FROM relevance_entity_mentions WHERE document_id = ? AND mentioned = 1",
            (document_id,),
        ).fetchall()
        return [r["entity_name"] for r in rows]

    # --- datapoints ----------------------------------------------------------------

    def insert_datapoints(
        self,
        document_id: int,
        datapoints: list[Datapoint],
        *,
        model_version: str,
        project_config_hash: str,
    ) -> list[int]:
        self.conn.execute("DELETE FROM datapoints WHERE document_id = ?", (document_id,))
        ids: list[int] = []
        for dp in datapoints:
            cur = self.conn.execute(
                """INSERT INTO datapoints
                   (document_id, entity_name, indicator_name, assessment, evidence_quote,
                    grounding_status, grounding_score, verification_status, verification_note,
                    model_version, project_config_hash, extracted_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    document_id, dp.entity_name, dp.indicator_name, dp.assessment, dp.evidence_quote,
                    dp.grounding_status.value, None, dp.verification_status.value, dp.verification_note,
                    model_version, project_config_hash, _now(),
                ),
            )
            ids.append(cur.lastrowid)
        self.conn.commit()
        return ids

    def set_grounding_score(self, datapoint_id: int, score: float | None) -> None:
        self.conn.execute(
            "UPDATE datapoints SET grounding_score = ? WHERE id = ?", (score, datapoint_id)
        )
        self.conn.commit()

    def datapoints_for_document(self, document_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM datapoints WHERE document_id = ? ORDER BY id", (document_id,)
        ).fetchall()

    def update_verification(self, datapoint_id: int, status: VerificationStatus, note: str) -> None:
        self.conn.execute(
            "UPDATE datapoints SET verification_status = ?, verification_note = ? WHERE id = ?",
            (status.value, note, datapoint_id),
        )
        self.conn.commit()

    def datapoints_for(
        self, entity: str | None = None, indicator: str | None = None
    ) -> list[sqlite3.Row]:
        query = """
            SELECT dp.*, d.filename, d.title FROM datapoints dp
            JOIN documents d ON d.id = dp.document_id
            WHERE 1=1
        """
        params: list[str] = []
        if entity:
            query += " AND dp.entity_name = ?"
            params.append(entity)
        if indicator:
            query += " AND dp.indicator_name = ?"
            params.append(indicator)
        query += " ORDER BY dp.entity_name, dp.indicator_name, d.filename"
        return self.conn.execute(query, params).fetchall()

    def datapoints_with_review(
        self, entity: str | None = None, indicator: str | None = None, review_status: str | None = None
    ) -> list[sqlite3.Row]:
        """Like datapoints_for, plus the analyst's own review status/note (defaulting
        to 'unreviewed' for datapoints no one has looked at yet)."""
        query = """
            SELECT dp.*, d.filename, d.title, d.filepath,
                   COALESCE(ar.status, 'unreviewed') AS review_status,
                   COALESCE(ar.note, '') AS review_note
            FROM datapoints dp
            JOIN documents d ON d.id = dp.document_id
            LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id
            WHERE 1=1
        """
        params: list[str] = []
        if entity:
            query += " AND dp.entity_name = ?"
            params.append(entity)
        if indicator:
            query += " AND dp.indicator_name = ?"
            params.append(indicator)
        if review_status:
            query += " AND COALESCE(ar.status, 'unreviewed') = ?"
            params.append(review_status)
        query += " ORDER BY dp.entity_name, dp.indicator_name, d.filename, dp.id"
        return self.conn.execute(query, params).fetchall()

    def set_review(self, datapoint_id: int, status: str, note: str) -> None:
        self.conn.execute(
            """INSERT INTO analyst_review (datapoint_id, status, note, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(datapoint_id) DO UPDATE SET status=excluded.status,
                   note=excluded.note, updated_at=excluded.updated_at""",
            (datapoint_id, status, note, _now()),
        )
        self.conn.commit()

    def entity_indicator_pairs(self) -> list[tuple[str, str]]:
        rows = self.conn.execute(
            "SELECT DISTINCT entity_name, indicator_name FROM datapoints ORDER BY entity_name, indicator_name"
        ).fetchall()
        return [(r["entity_name"], r["indicator_name"]) for r in rows]

    def get_indicator_summary(self, entity: str, indicator: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM indicator_summaries WHERE entity_name = ? AND indicator_name = ?",
            (entity, indicator),
        ).fetchone()

    def set_indicator_summary(self, entity: str, indicator: str, summary: str, ids_hash: str) -> None:
        self.conn.execute(
            """INSERT INTO indicator_summaries (entity_name, indicator_name, summary, datapoint_ids_hash, generated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(entity_name, indicator_name) DO UPDATE SET summary=excluded.summary,
                   datapoint_ids_hash=excluded.datapoint_ids_hash, generated_at=excluded.generated_at""",
            (entity, indicator, summary, ids_hash, _now()),
        )
        self.conn.commit()

    def relevance_summary_rows(self) -> list[sqlite3.Row]:
        query = """
            SELECT d.filename, d.title, rv.document_relevant,
                   GROUP_CONCAT(DISTINCT CASE WHEN rem.mentioned = 1 THEN rem.entity_name END) AS entities_mentioned,
                   GROUP_CONCAT(DISTINCT NULLIF(rem.indicators_touched, '')) AS indicators_touched,
                   GROUP_CONCAT(DISTINCT CASE WHEN rem.mentioned = 1 THEN rem.reason END) AS reason_summary
            FROM documents d
            JOIN relevance_verdicts rv ON rv.document_id = d.id
            LEFT JOIN relevance_entity_mentions rem ON rem.document_id = d.id
            GROUP BY d.id
            ORDER BY d.filename
        """
        return self.conn.execute(query).fetchall()

    def relevance_entity_rows(self) -> list[sqlite3.Row]:
        query = """
            SELECT d.filename, rem.entity_name, rem.mentioned, rem.indicators_touched,
                   rem.reason, rem.scan_llm_disagreement
            FROM relevance_entity_mentions rem
            JOIN documents d ON d.id = rem.document_id
            ORDER BY d.filename, rem.entity_name
        """
        return self.conn.execute(query).fetchall()

    # --- llm call logging ----------------------------------------------------------

    def log_llm_call(self, document_id: int, stage: str, usage) -> None:
        self.conn.execute(
            """INSERT INTO llm_calls
               (document_id, stage, input_tokens, output_tokens,
                cache_read_input_tokens, cache_creation_input_tokens, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                document_id, stage,
                getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None),
                getattr(usage, "cache_read_input_tokens", None),
                getattr(usage, "cache_creation_input_tokens", None),
                _now(),
            ),
        )
        self.conn.commit()

    # --- status ----------------------------------------------------------------

    def summary_counts(self) -> dict:
        def scalar(query: str) -> int:
            return self.conn.execute(query).fetchone()[0]

        return {
            "documents_total": scalar("SELECT COUNT(*) FROM documents"),
            "documents_ok": scalar("SELECT COUNT(*) FROM documents WHERE ingestion_status = 'ok'"),
            "documents_empty_text": scalar("SELECT COUNT(*) FROM documents WHERE ingestion_status = 'empty_text'"),
            "documents_error": scalar("SELECT COUNT(*) FROM documents WHERE ingestion_status = 'error'"),
            "relevance_done": scalar("SELECT COUNT(*) FROM relevance_verdicts"),
            "relevant_documents": scalar("SELECT COUNT(*) FROM relevance_verdicts WHERE document_relevant = 1"),
            "datapoints_total": scalar("SELECT COUNT(*) FROM datapoints"),
            "datapoints_pending_verification": scalar(
                "SELECT COUNT(*) FROM datapoints WHERE verification_status = 'pending'"
            ),
            "datapoints_supported": scalar(
                "SELECT COUNT(*) FROM datapoints WHERE verification_status = 'supported'"
            ),
            "datapoints_flagged": scalar(
                "SELECT COUNT(*) FROM datapoints WHERE verification_status IN ('overstated', 'unsupported')"
            ),
            "scan_llm_disagreements": scalar(
                "SELECT COUNT(*) FROM relevance_entity_mentions WHERE scan_llm_disagreement = 1"
            ),
        }
