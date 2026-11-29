"""What happened to each retrieved report during screening -- one definition, shared by the
web app's "Not used" list and review gate, their funnel counts, and the checks on which re-check actions apply.

Pure functions over a row from TriageStore.screening_rows(); no database or file access.
"""

from __future__ import annotations

from typing import Mapping

USED = "used"                    # judged relevant, findings extracted
NO_FINDINGS = "no_findings"      # judged relevant (or included by the analyst), nothing extracted
NOT_RELEVANT = "not_relevant"    # the model read it and said no
SKIPPED = "skipped"              # keyword pre-filter: name/alias not found, no model call
UNJUDGED = "unjudged"            # readable, but no verdict yet (not run, or the model call failed)
UNREADABLE = "unreadable"        # empty or unparseable file; never judged

# Cases that most need a human look come first, so the tab opens on them rather than on
# the (many) reports that simply worked.
OUTCOME_ORDER = [SKIPPED, NOT_RELEVANT, UNJUDGED, UNREADABLE, NO_FINDINGS, USED]

# Which re-check applies to which outcome. Re-asking the model about a report it already
# read and rejected would just repeat its answer, so those get the analyst override
# ("include") instead; a report the model never saw gets asked.
ASK_MODEL = "ask_model"
INCLUDE = "include"
ACTIONS_BY_OUTCOME = {
    SKIPPED: ASK_MODEL,
    UNJUDGED: ASK_MODEL,
    NOT_RELEVANT: INCLUDE,
}


def classify(row: Mapping, current_config_hash: str) -> dict:
    """outcome, plus two flags: included_by_analyst (the model said no, the analyst said
    include) and stale (the model judged it against an earlier indicator list than the
    project has now -- its verdict may not reflect today's indicators)."""
    source = row["verdict_source"]
    findings = row["finding_count"]

    if row["ingestion_status"] != "ok":
        outcome = UNREADABLE
    elif source is None:
        outcome = UNJUDGED
    elif source == "scan_fastpath":
        outcome = SKIPPED
    elif not row["document_relevant"]:
        outcome = NOT_RELEVANT
    elif findings == 0:
        outcome = NO_FINDINGS
    else:
        outcome = USED

    return {
        "outcome": outcome,
        "included_by_analyst": source == "analyst_override",
        "stale": source == "llm" and row["project_config_hash"] != current_config_hash,
    }


def funnel(outcomes: list[str]) -> dict[str, int]:
    """Counts per outcome (every outcome present, zero if none) plus the total."""
    counts = {outcome: 0 for outcome in OUTCOME_ORDER}
    for outcome in outcomes:
        counts[outcome] += 1
    counts["total"] = len(outcomes)
    return counts


def allowed_action(outcome: str) -> str | None:
    return ACTIONS_BY_OUTCOME.get(outcome)
