"""Scores the pipeline's verdicts against the analyst's own confirm/dismiss decisions.

Pure functions over plain rows -- no database or file access (triage.eval.report does the
collecting and rendering), so every number here is testable from a list of dicts.

What this can and can't say: an analyst only ever decides on findings the pipeline
already surfaced, so these numbers measure the *precision* of what it showed them.
Findings it missed, and documents it wrongly judged irrelevant, never reach a reviewer
and are invisible here -- see CAVEATS, which every rendered report carries.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Mapping

CONFIRMED = "confirmed"
DISMISSED = "dismissed"
# The verification verdicts that mean "the pipeline doesn't stand behind this finding".
FLAGGED_STATUSES = frozenset({"overstated", "unsupported"})

CAVEATS = (
    "Measures precision of surfaced findings only. Findings the pipeline missed, and "
    "documents it wrongly judged irrelevant, are never shown to an analyst, so recall "
    "and relevance-triage accuracy are not measured here.",
    "Analysts saw each finding's verification badge before deciding, so agreement may be "
    "inflated by anchoring.",
    "Auto-confirmed findings are excluded (they restate the pipeline's own verdict). "
    "Because auto-triage confirms exact-quote, supported findings, human labels in that "
    "bucket only cover the ones an analyst chose to open -- a selected sample.",
    "Small samples: read the confidence interval, not just the percentage.",
)


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for k successes in n trials. Preferred over the plain
    normal approximation here because it stays sensible at the small n and the
    extreme rates (0% / 100%) this data produces. None when n == 0."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass(frozen=True)
class Rate:
    """k out of n, with its interval. value/interval are None when n == 0 -- an empty
    bucket has no rate, which is different from a rate of 0%."""

    k: int
    n: int

    @property
    def value(self) -> float | None:
        return self.k / self.n if self.n else None

    @property
    def interval(self) -> tuple[float, float] | None:
        return wilson_interval(self.k, self.n)


@dataclass
class Bucket:
    confirmed: int = 0
    dismissed: int = 0

    @property
    def labeled(self) -> int:
        return self.confirmed + self.dismissed

    @property
    def confirm_rate(self) -> Rate:
        return Rate(self.confirmed, self.labeled)


@dataclass
class ScoreReport:
    counts: dict[str, int]  # total / human_labeled / auto_rule / unlabeled, summed over projects
    confirmed: int = 0
    dismissed: int = 0
    by_verification: dict[str, Bucket] = field(default_factory=dict)
    by_grounding: dict[str, Bucket] = field(default_factory=dict)
    by_indicator: dict[str, Bucket] = field(default_factory=dict)
    # Treating "overstated"/"unsupported" as the pipeline predicting the analyst will
    # dismiss: of the findings it flagged, how many were dismissed (precision); of the
    # findings the analyst dismissed, how many it had flagged (recall).
    flag_precision: Rate = Rate(0, 0)
    flag_recall: Rate = Rate(0, 0)

    @property
    def labeled(self) -> int:
        return self.confirmed + self.dismissed


def _tally(buckets: dict[str, Bucket], key: str, decision: str) -> None:
    bucket = buckets.setdefault(key, Bucket())
    if decision == CONFIRMED:
        bucket.confirmed += 1
    else:
        bucket.dismissed += 1


def score_findings(rows: Iterable[Mapping], counts: dict[str, int]) -> ScoreReport:
    """rows: human-labeled findings, each with verification_status, grounding_status,
    indicator_name and decision ('confirmed' | 'dismissed'). counts: the label-coverage
    numbers (see TriageStore.review_label_counts), passed through for the report."""
    report = ScoreReport(counts=dict(counts))
    flagged = flagged_dismissed = 0

    for row in rows:
        decision = row["decision"]
        if decision not in (CONFIRMED, DISMISSED):
            raise ValueError(f"not a human decision: {decision!r}")

        if decision == CONFIRMED:
            report.confirmed += 1
        else:
            report.dismissed += 1

        _tally(report.by_verification, row["verification_status"], decision)
        _tally(report.by_grounding, row["grounding_status"], decision)
        _tally(report.by_indicator, row["indicator_name"], decision)

        if row["verification_status"] in FLAGGED_STATUSES:
            flagged += 1
            if decision == DISMISSED:
                flagged_dismissed += 1

    report.flag_precision = Rate(flagged_dismissed, flagged)
    report.flag_recall = Rate(flagged_dismissed, report.dismissed)
    return report
