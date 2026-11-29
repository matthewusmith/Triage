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
    -- 'llm' (the normal Pass 0 call) or 'scan_fastpath' (routed around the LLM call
    -- because the deterministic entity/alias scan found zero matches -- see
    -- triage.pipeline.relevance). Always visible/overridable, never a silent drop.
    verdict_source TEXT NOT NULL DEFAULT 'llm',
    -- Set only when an analyst overrides a "not relevant" verdict (verdict_source becomes
    -- 'analyst_override'): what the verdict's source was before, and when. The model's own
    -- per-entity reasoning stays in relevance_entity_mentions, untouched.
    prior_source TEXT,
    overridden_at TEXT,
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
    -- When the described event happened (YYYY / YYYY-MM / YYYY-MM-DD). NULL = never
    -- dated (a finding extracted before this column existed -- see
    -- triage.pipeline.dating); '' = dated, and the report doesn't say.
    event_date TEXT,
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
    -- 'human' (an analyst clicked confirm/dismiss) or 'auto_rule' (confidence-based
    -- auto-triage -- see TriageStore.apply_auto_triage). Opening the row and
    -- confirming/dismissing it by hand always overwrites this back to 'human'.
    source TEXT NOT NULL DEFAULT 'human',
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

-- The sourced roll-up report per (entity, indicator): the model's claims as JSON, each
-- citing datapoint ids. datapoint_hash fingerprints the evidence it was written from
-- (see triage.pipeline.reports.evidence_hash), so the UI can say when it has gone stale.
CREATE TABLE IF NOT EXISTS indicator_reports (
    entity_name TEXT NOT NULL,
    indicator_name TEXT NOT NULL,
    report_json TEXT NOT NULL,
    datapoint_hash TEXT NOT NULL,
    model_version TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    PRIMARY KEY (entity_name, indicator_name)
);

-- A log of Tavily-search job submissions (not manual uploads), purely for the
-- analyst's own visibility into what/when was searched -- see
-- TriageStore.start_search_run. Independent of documents/datapoints; a run's
-- indicator_names is a comma-joined snapshot of what was active at submission time,
-- since project.yaml's own indicator list only ever reflects the most recent search.
CREATE TABLE IF NOT EXISTS search_runs (
    id INTEGER PRIMARY KEY,
    entity_name TEXT NOT NULL,
    time_range TEXT,
    start_date TEXT,
    end_date TEXT,
    indicator_names TEXT NOT NULL DEFAULT '',
    fetched_count INTEGER,
    written_count INTEGER,
    skipped_empty_count INTEGER,
    status TEXT NOT NULL DEFAULT 'running',
    error_message TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_search_runs_entity ON search_runs(entity_name);

-- One continuous, persisted conversation per entity -- an analyst asking the LLM to
-- search the entity's own retrieved reports for something outside the indicator
-- taxonomy (see TriageStore.ok_documents / triage.llm.prompts.build_chat_system_prompt).
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY,
    entity_name TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_entity ON chat_messages(entity_name);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TriageStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self) -> None:
        """Brings a project's existing database up to the current schema. Runs on
        every open, regardless of whether it was last touched by the CLI, a
        background job, or a read-only webapp request:

        1. Re-runs the full schema script. Every statement in it is `CREATE TABLE/
           INDEX IF NOT EXISTS`, so this is a genuine no-op against a table that
           already exists (SQLite doesn't diff columns on IF NOT EXISTS) -- its only
           effect is creating a table introduced after this database was first
           created (e.g. search_runs), which init_db() alone wouldn't do for an
           existing real project's database.
        2. Backfills columns added to an already-existing table after the fact
           (verdict_source, source) via PRAGMA table_info + ALTER TABLE, since step 1
           can't add columns to a table SQLite considers already "created".
        """
        self.conn.executescript(_SCHEMA)
        self.conn.commit()
        self._add_column_if_missing("relevance_verdicts", "verdict_source", "TEXT NOT NULL DEFAULT 'llm'")
        self._add_column_if_missing("analyst_review", "source", "TEXT NOT NULL DEFAULT 'human'")
        self._add_column_if_missing("relevance_verdicts", "prior_source", "TEXT")
        self._add_column_if_missing("relevance_verdicts", "overridden_at", "TEXT")
        self._add_column_if_missing("datapoints", "event_date", "TEXT")

    def _add_column_if_missing(self, table: str, column: str, definition: str) -> None:
        if not self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone():
            return  # table doesn't exist yet -- init_db() will create it with this column already present
        existing = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            self.conn.commit()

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

    def documents_needing_dating(self, limit: int | None = None) -> list[sqlite3.Row]:
        query = """
            SELECT DISTINCT d.* FROM documents d
            JOIN datapoints dp ON dp.document_id = d.id
            WHERE dp.event_date IS NULL
            ORDER BY d.filename
        """
        rows = self.conn.execute(query).fetchall()
        return rows[:limit] if limit else rows

    def update_event_date(self, datapoint_id: int, event_date: str) -> None:
        self.conn.execute("UPDATE datapoints SET event_date = ? WHERE id = ?", (event_date, datapoint_id))
        self.conn.commit()

    def count_undated_datapoints(self, entity: str, indicator: str) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM datapoints WHERE entity_name = ? AND indicator_name = ? AND event_date IS NULL",
            (entity, indicator),
        ).fetchone()[0]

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
               (document_id, document_relevant, model_version, project_config_hash, verdict_source, created_at)
               VALUES (?, ?, ?, ?, 'llm', ?)""",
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

    def insert_relevance_verdict_fastpath(
        self,
        document_id: int,
        entity_scan_hits: dict[str, EntityScanHit],
        *,
        project_config_hash: str,
    ) -> None:
        """Routes a document with zero entity/alias scan hits to a deterministic
        'not relevant' verdict instead of an LLM call (see triage.pipeline.relevance).
        Recorded in the same tables as a normal verdict, distinguished only by
        verdict_source='scan_fastpath' -- stays visible in the UI/export and gets
        reprocessed through the full LLM path by a `--force` rerun like any other
        document, so nothing is silently dropped."""
        self.conn.execute("DELETE FROM relevance_verdicts WHERE document_id = ?", (document_id,))
        self.conn.execute("DELETE FROM relevance_entity_mentions WHERE document_id = ?", (document_id,))
        self.conn.execute(
            """INSERT INTO relevance_verdicts
               (document_id, document_relevant, model_version, project_config_hash, verdict_source, created_at)
               VALUES (?, 0, 'scan_fastpath', ?, 'scan_fastpath', ?)""",
            (document_id, project_config_hash, _now()),
        )
        for entity_name in entity_scan_hits:
            self.conn.execute(
                """INSERT INTO relevance_entity_mentions
                   (document_id, entity_name, mentioned, indicators_touched, reason, scan_llm_disagreement)
                   VALUES (?, ?, 0, '', ?, 0)""",
                (document_id, entity_name, "No entity/alias match found by the deterministic pre-filter scan."),
            )
        self.conn.commit()

    def relevant_entities_for(self, document_id: int) -> list[str]:
        """The entities extraction should look for in this document: the ones the model
        marked as mentioned -- or, for a report the analyst included over the model's
        "not relevant" verdict, every entity the model was asked about (its own
        `mentioned` flags are exactly what the analyst disagreed with)."""
        verdict = self.conn.execute(
            "SELECT verdict_source FROM relevance_verdicts WHERE document_id = ?", (document_id,)
        ).fetchone()
        where = "" if verdict and verdict["verdict_source"] == "analyst_override" else " AND mentioned = 1"
        rows = self.conn.execute(
            f"SELECT entity_name FROM relevance_entity_mentions WHERE document_id = ?{where}",
            (document_id,),
        ).fetchall()
        return [r["entity_name"] for r in rows]

    def override_relevance(self, document_ids: list[int]) -> int:
        """Marks reports the model judged not relevant as relevant, on the analyst's
        say-so, so extraction will run on them. Records what the verdict was before
        (prior_source) and when (overridden_at) instead of erasing it; a report with no
        verdict, or already overridden, is left alone. Returns how many changed."""
        changed = 0
        for document_id in document_ids:
            cur = self.conn.execute(
                """UPDATE relevance_verdicts
                   SET document_relevant = 1, prior_source = verdict_source,
                       verdict_source = 'analyst_override', overridden_at = ?
                   WHERE document_id = ? AND verdict_source != 'analyst_override'""",
                (_now(), document_id),
            )
            changed += cur.rowcount
        self.conn.commit()
        return changed

    def screening_rows(self) -> list[sqlite3.Row]:
        """One row per stored report with its screening verdict (if any) and how many
        findings came out of it -- everything the "Not used" list and review gate need except the
        per-entity reasoning (see relevance_mentions_by_document)."""
        return self.conn.execute(
            """SELECT d.id AS document_id, d.filename, d.filepath, d.char_count, d.ingestion_status,
                      rv.document_relevant, rv.verdict_source, rv.model_version,
                      rv.project_config_hash, rv.created_at AS judged_at,
                      rv.prior_source, rv.overridden_at,
                      (SELECT COUNT(*) FROM datapoints dp WHERE dp.document_id = d.id) AS finding_count,
                      (SELECT GROUP_CONCAT(DISTINCT dp.indicator_name)
                         FROM datapoints dp WHERE dp.document_id = d.id) AS finding_indicators
               FROM documents d
               LEFT JOIN relevance_verdicts rv ON rv.document_id = d.id
               ORDER BY d.id"""
        ).fetchall()

    def relevance_mentions_by_document(self) -> dict[int, list[dict]]:
        """The model's per-entity judgement for every report: mentioned or not, which
        indicators it said were touched, its one-line reason, and whether the
        deterministic scan found the name where the model said it wasn't there."""
        out: dict[int, list[dict]] = {}
        for r in self.conn.execute(
            """SELECT document_id, entity_name, mentioned, indicators_touched, reason, scan_llm_disagreement
               FROM relevance_entity_mentions ORDER BY document_id, id"""
        ):
            out.setdefault(r["document_id"], []).append({
                "entity": r["entity_name"],
                "mentioned": bool(r["mentioned"]),
                "indicators_touched": [i for i in (r["indicators_touched"] or "").split(",") if i],
                "reason": r["reason"] or "",
                "scan_disagreement": bool(r["scan_llm_disagreement"]),
            })
        return out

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
                   (document_id, entity_name, indicator_name, assessment, evidence_quote, event_date,
                    grounding_status, grounding_score, verification_status, verification_note,
                    model_version, project_config_hash, extracted_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    document_id, dp.entity_name, dp.indicator_name, dp.assessment, dp.evidence_quote,
                    dp.event_date, dp.grounding_status.value, None, dp.verification_status.value, dp.verification_note,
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

    def _review_filters(
        self,
        entity: str | None,
        indicator: str | None,
        review_status: str | None,
        verification_status: str | None,
        document_id: int | None = None,
    ) -> tuple[str, list[str]]:
        clauses: list[str] = []
        params: list[str] = []
        if entity:
            clauses.append("dp.entity_name = ?")
            params.append(entity)
        if indicator:
            clauses.append("dp.indicator_name = ?")
            params.append(indicator)
        if document_id is not None:
            clauses.append("dp.document_id = ?")
            params.append(document_id)
        if review_status == "auto_confirmed":
            # A synthetic review_status value, not a real analyst_review.status --
            # narrows "confirmed" down to just the auto-triage subset for auditing
            # (see apply_auto_triage). The plain "confirmed" filter still matches both.
            clauses.append("COALESCE(ar.status, 'unreviewed') = 'confirmed'")
            clauses.append("COALESCE(ar.source, 'human') = 'auto_rule'")
        elif review_status:
            clauses.append("COALESCE(ar.status, 'unreviewed') = ?")
            params.append(review_status)
        if verification_status:
            clauses.append("dp.verification_status = ?")
            params.append(verification_status)
        where = (" AND " + " AND ".join(clauses)) if clauses else ""
        return where, params

    # A report's place in the by_report queue, from the state of *all* its findings
    # (deliberately not narrowed by whatever filter is active): 0 = it has a flagged
    # (overstated/unsupported) finding nobody has reviewed yet, 1 = it has some
    # unreviewed finding, 2 = every finding is reviewed. Flagged-first prioritization
    # therefore survives, just applied to whole reports instead of single findings.
    _REPORT_PRIORITY_SQL = """(
        SELECT MIN(CASE
            WHEN dp2.verification_status IN ('overstated', 'unsupported')
                 AND COALESCE(ar2.status, 'unreviewed') = 'unreviewed' THEN 0
            WHEN COALESCE(ar2.status, 'unreviewed') = 'unreviewed' THEN 1
            ELSE 2 END)
        FROM datapoints dp2
        LEFT JOIN analyst_review ar2 ON ar2.datapoint_id = dp2.id
        WHERE dp2.document_id = dp.document_id
    )"""

    @classmethod
    def _order_clause(cls, sort: str) -> str:
        """ORDER BY for datapoints_with_review / finding_queue -- one definition, so the
        Findings table and the reader's queue can never disagree about order. Needs the
        callers' aliases: dp (datapoints), d (documents), ar (analyst_review).

        by_report: reports needing attention first (see _REPORT_PRIORITY_SQL), then in
        ingest order; within a report, grouped by indicator. Every finding from one
        report is contiguous, which is the whole point -- reviewing walks a report once
        instead of revisiting it under each indicator."""
        base = "dp.entity_name, dp.indicator_name, d.filename, dp.id"
        if sort == "needs_review_first":
            return (
                "CASE WHEN dp.verification_status IN ('overstated', 'unsupported') THEN 0 ELSE 1 END, "
                "CASE WHEN COALESCE(ar.status, 'unreviewed') = 'unreviewed' THEN 0 ELSE 1 END, " + base
            )
        if sort == "by_report":
            return f"{cls._REPORT_PRIORITY_SQL}, d.id, dp.entity_name, dp.indicator_name, dp.id"
        return base

    def finding_queue(
        self,
        entity: str | None = None,
        indicator: str | None = None,
        review_status: str | None = None,
        verification_status: str | None = None,
        document_id: int | None = None,
        sort: str = "default",
    ) -> list[sqlite3.Row]:
        """Every matching finding's (id, document_id) in `sort` order, unpaginated -- the
        reader's navigation list. Ids only, so it stays cheap for a whole project, and
        it shares _review_filters/_order_clause with datapoints_with_review so the two
        always agree on what matches and in what order."""
        where, params = self._review_filters(entity, indicator, review_status, verification_status, document_id)
        return self.conn.execute(
            f"""SELECT dp.id, dp.document_id
                FROM datapoints dp
                JOIN documents d ON d.id = dp.document_id
                LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id
                WHERE 1=1{where}
                ORDER BY {self._order_clause(sort)}""",
            params,
        ).fetchall()

    def document_review_progress(self, document_ids: list[int]) -> dict[int, dict[str, int]]:
        """Per report: how many findings it has in total, how many the analyst has
        decided, and how many flagged ones are still undecided. Unfiltered on purpose --
        a report's progress is a property of the report, not of the current view."""
        if not document_ids:
            return {}
        marks = ",".join("?" for _ in document_ids)
        rows = self.conn.execute(
            f"""SELECT dp.document_id,
                       COUNT(*) AS total,
                       SUM(COALESCE(ar.status, 'unreviewed') != 'unreviewed') AS reviewed,
                       SUM(dp.verification_status IN ('overstated', 'unsupported')
                           AND COALESCE(ar.status, 'unreviewed') = 'unreviewed') AS flagged_unreviewed
                FROM datapoints dp
                LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id
                WHERE dp.document_id IN ({marks})
                GROUP BY dp.document_id""",
            list(document_ids),
        ).fetchall()
        return {
            r["document_id"]: {
                "total": r["total"], "reviewed": r["reviewed"], "flagged_unreviewed": r["flagged_unreviewed"],
            }
            for r in rows
        }

    def datapoints_with_review(
        self,
        entity: str | None = None,
        indicator: str | None = None,
        review_status: str | None = None,
        verification_status: str | None = None,
        document_id: int | None = None,
        sort: str = "default",
        limit: int | None = None,
        offset: int = 0,
    ) -> list[sqlite3.Row]:
        """Like datapoints_for, plus the analyst's own review status/note/source
        (defaulting to 'unreviewed'/'human' for datapoints no one has looked at yet).

        sort='needs_review_first' bubbles flagged (overstated/unsupported) and
        still-unreviewed findings to the top; sort='by_report' keeps each report's
        findings together (see _order_clause); sort='default' keeps the original
        entity/indicator/filename/id ordering. limit/offset paginate; omitting limit
        returns every matching row, as before. document_id narrows to every finding
        from one report regardless of the other filters -- the report reader's
        "other findings in this report" list uses this to see past whatever
        indicator/status/review filter is active in the Findings tab."""
        where, params = self._review_filters(entity, indicator, review_status, verification_status, document_id)
        order = self._order_clause(sort)
        query = f"""
            SELECT dp.*, d.filename, d.title, d.filepath,
                   COALESCE(ar.status, 'unreviewed') AS review_status,
                   COALESCE(ar.note, '') AS review_note,
                   COALESCE(ar.source, 'human') AS review_source
            FROM datapoints dp
            JOIN documents d ON d.id = dp.document_id
            LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id
            WHERE 1=1{where}
            ORDER BY {order}
        """
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params = [*params, limit, offset]
        return self.conn.execute(query, params).fetchall()

    def count_datapoints_with_review(
        self,
        entity: str | None = None,
        indicator: str | None = None,
        review_status: str | None = None,
        verification_status: str | None = None,
        document_id: int | None = None,
    ) -> int:
        where, params = self._review_filters(entity, indicator, review_status, verification_status, document_id)
        query = f"""
            SELECT COUNT(*) FROM datapoints dp
            LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id
            WHERE 1=1{where}
        """
        return self.conn.execute(query, params).fetchone()[0]

    def set_review(self, datapoint_id: int, status: str, note: str | None, *, source: str = "human") -> None:
        """note=None records the decision and leaves any note the analyst already wrote on the
        finding exactly as it was -- deciding a whole group at once must not wipe the notes
        on its individual findings."""
        self.conn.execute(
            """INSERT INTO analyst_review (datapoint_id, status, note, source, updated_at)
               VALUES (?, ?, COALESCE(?, ''), ?, ?)
               ON CONFLICT(datapoint_id) DO UPDATE SET status=excluded.status,
                   note=COALESCE(?, analyst_review.note), source=excluded.source, updated_at=excluded.updated_at""",
            (datapoint_id, status, note, source, _now(), note),
        )
        self.conn.commit()

    def human_labeled_findings(self) -> list[sqlite3.Row]:
        """Findings an analyst personally confirmed or dismissed -- the only ground
        truth this database has. Deliberately excludes source='auto_rule' rows: those
        are the pipeline's own grounding/verification verdicts restated as a decision,
        so scoring the pipeline against them would be circular."""
        return self.conn.execute(
            """SELECT dp.id, dp.entity_name, dp.indicator_name, dp.grounding_status,
                      dp.verification_status, ar.status AS decision
               FROM datapoints dp
               JOIN analyst_review ar ON ar.datapoint_id = dp.id
               WHERE ar.source = 'human' AND ar.status IN ('confirmed', 'dismissed')
               ORDER BY dp.id"""
        ).fetchall()

    def review_label_counts(self) -> dict[str, int]:
        """How much of the findings table is usable as ground truth: total findings,
        human_labeled, auto_rule (excluded from scoring), and unlabeled (never opened,
        or reset to 'unreviewed')."""
        total, human, auto = self.conn.execute(
            """SELECT COUNT(*),
                      COALESCE(SUM(ar.source = 'human' AND ar.status IN ('confirmed', 'dismissed')), 0),
                      COALESCE(SUM(ar.source = 'auto_rule'), 0)
               FROM datapoints dp LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id"""
        ).fetchone()
        return {"total": total, "human_labeled": human, "auto_rule": auto, "unlabeled": total - human - auto}

    # --- confidence-based auto-triage ------------------------------------------------

    AUTO_TRIAGE_GROUNDING_STATUS = "confirmed"  # GroundingStatus.CONFIRMED.value
    AUTO_TRIAGE_VERIFICATION_STATUS = "supported"  # VerificationStatus.SUPPORTED.value
    AUTO_TRIAGE_NOTE = "Auto-confirmed: exact quote match + supported verification."

    def auto_triage_candidates(self, entity: str | None = None) -> list[sqlite3.Row]:
        """Datapoints eligible for confidence-based auto-triage: an exact
        (non-fuzzy) grounding match, an independently-supported verification verdict,
        and not yet reviewed by anyone -- an explicit, analyst-triggered action (see
        apply_auto_triage), never something a pipeline run applies on its own."""
        query = """
            SELECT dp.id FROM datapoints dp
            LEFT JOIN analyst_review ar ON ar.datapoint_id = dp.id
            WHERE dp.grounding_status = ? AND dp.verification_status = ?
              AND COALESCE(ar.status, 'unreviewed') = 'unreviewed'
        """
        params = [self.AUTO_TRIAGE_GROUNDING_STATUS, self.AUTO_TRIAGE_VERIFICATION_STATUS]
        if entity:
            query += " AND dp.entity_name = ?"
            params.append(entity)
        return self.conn.execute(query, params).fetchall()

    def apply_auto_triage(self, entity: str | None = None) -> int:
        """Marks every auto_triage_candidates() row confirmed with source='auto_rule'.
        Never touches a row a human has already reviewed (candidates are re-selected
        fresh, not cached) -- opening any of these in the report view and clicking
        Confirm/Dismiss overwrites it back to source='human', always one click away."""
        candidates = self.auto_triage_candidates(entity)
        for row in candidates:
            self.set_review(row["id"], "confirmed", self.AUTO_TRIAGE_NOTE, source="auto_rule")
        return len(candidates)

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

    def get_indicator_report(self, entity: str, indicator: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM indicator_reports WHERE entity_name = ? AND indicator_name = ?",
            (entity, indicator),
        ).fetchone()

    def set_indicator_report(
        self, entity: str, indicator: str, report_json: str, datapoint_hash: str, model_version: str
    ) -> None:
        self.conn.execute(
            """INSERT INTO indicator_reports
                   (entity_name, indicator_name, report_json, datapoint_hash, model_version, generated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(entity_name, indicator_name) DO UPDATE SET report_json=excluded.report_json,
                   datapoint_hash=excluded.datapoint_hash, model_version=excluded.model_version,
                   generated_at=excluded.generated_at""",
            (entity, indicator, report_json, datapoint_hash, model_version, _now()),
        )
        self.conn.commit()

    def relevance_summary_rows(self) -> list[sqlite3.Row]:
        query = """
            SELECT d.filename, d.title, rv.document_relevant, rv.verdict_source,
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

    # --- search runs -------------------------------------------------------------

    def start_search_run(self, entity_name: str, date_params: dict, indicator_names: list[str]) -> int:
        """Logs the start of a Tavily-search job submission (not a manual upload) --
        purely descriptive/audit metadata for the sidebar, independent of documents/
        datapoints. date_params mirrors resolve_date_params()'s three shapes: a
        time_range preset, an explicit start/end range, or {} for all time."""
        cur = self.conn.execute(
            """INSERT INTO search_runs
               (entity_name, time_range, start_date, end_date, indicator_names, status, started_at)
               VALUES (?, ?, ?, ?, ?, 'running', ?)""",
            (
                entity_name, date_params.get("time_range"), date_params.get("start_date"),
                date_params.get("end_date"), ",".join(indicator_names), _now(),
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    def complete_search_run(self, run_id: int, *, fetched: int, written: int, skipped_empty: int) -> None:
        self.conn.execute(
            """UPDATE search_runs SET status='done', fetched_count=?, written_count=?,
               skipped_empty_count=?, completed_at=? WHERE id=?""",
            (fetched, written, skipped_empty, _now(), run_id),
        )
        self.conn.commit()

    def fail_search_run(self, run_id: int, error_message: str) -> None:
        self.conn.execute(
            "UPDATE search_runs SET status='error', error_message=?, completed_at=? WHERE id=?",
            (error_message, _now(), run_id),
        )
        self.conn.commit()

    def list_search_runs(self, entity_name: str | None = None) -> list[sqlite3.Row]:
        query = "SELECT * FROM search_runs"
        params: list[str] = []
        if entity_name:
            query += " WHERE entity_name = ?"
            params.append(entity_name)
        query += " ORDER BY started_at DESC, id DESC"
        return self.conn.execute(query, params).fetchall()

    def latest_ingested_at(self) -> str | None:
        """Newest document ingestion timestamp -- used as a "last searched" fallback
        for projects that predate search_runs tracking, so they don't read as never
        searched just because no run row exists for them."""
        row = self.conn.execute("SELECT MAX(ingested_at) FROM documents").fetchone()
        return row[0] if row else None

    def ok_documents(self) -> list[sqlite3.Row]:
        """Every successfully-ingested report, newest first -- the chat context
        builder's source list. Most-recent-first so a corpus over the char budget
        (see build_chat_system_prompt) drops its oldest reports, not its newest."""
        return self.conn.execute(
            "SELECT * FROM documents WHERE ingestion_status = 'ok' ORDER BY ingested_at DESC"
        ).fetchall()

    # --- chat --------------------------------------------------------------------

    def list_chat_messages(self, entity_name: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM chat_messages WHERE entity_name = ? ORDER BY id ASC",
            (entity_name,),
        ).fetchall()

    def add_chat_message(self, entity_name: str, role: str, content: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO chat_messages (entity_name, role, content, created_at) VALUES (?, ?, ?, ?)",
            (entity_name, role, content, _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    def clear_chat(self, entity_name: str) -> None:
        self.conn.execute("DELETE FROM chat_messages WHERE entity_name = ?", (entity_name,))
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
            "relevance_fastpathed": scalar(
                "SELECT COUNT(*) FROM relevance_verdicts WHERE verdict_source = 'scan_fastpath'"
            ),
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
