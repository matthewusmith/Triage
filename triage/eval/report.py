"""Collects labels from one or more project databases and renders a ScoreReport as a
table, JSON, or CSV. The scoring itself lives in triage.eval.score."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from triage.db.store import TriageStore
from triage.eval.score import CAVEATS, Bucket, Rate, ScoreReport, score_findings

PROJECT_CONFIG_FILENAME = "project.yaml"
DB_FILENAME = "triage.db"


def discover_project_dbs(projects_dir: Path) -> list[Path]:
    """Every <projects_dir>/<slug>/triage.db that belongs to a real project (has a
    project.yaml), in name order -- the layout the web app and `triage init` both use."""
    return [
        entry / DB_FILENAME
        for entry in sorted(p for p in Path(projects_dir).iterdir() if p.is_dir())
        if (entry / PROJECT_CONFIG_FILENAME).exists() and (entry / DB_FILENAME).exists()
    ]


def collect_and_score(db_paths: list[Path]) -> ScoreReport:
    """Pools every database's human labels into one report. Callers must pass paths
    that exist -- opening a missing one would silently create an empty database."""
    rows: list[dict] = []
    counts = {"total": 0, "human_labeled": 0, "auto_rule": 0, "unlabeled": 0}
    for db_path in db_paths:
        with TriageStore(db_path) as store:
            rows.extend(dict(r) for r in store.human_labeled_findings())
            for key, value in store.review_label_counts().items():
                counts[key] += value
    return score_findings(rows, counts)


# --- rendering ------------------------------------------------------------------------


def _pct(rate: Rate) -> str:
    if rate.value is None:
        return "n/a"
    lo, hi = rate.interval
    return f"{rate.value * 100:.0f}% ({lo * 100:.0f}-{hi * 100:.0f}%)"


def _bucket_rows(buckets: dict[str, Bucket]) -> list[tuple[str, Bucket]]:
    # Largest sample first: the rows that carry the most evidence lead.
    return sorted(buckets.items(), key=lambda kv: (-kv[1].labeled, kv[0]))


def _bucket_table(title: str, label: str, buckets: dict[str, Bucket]) -> list[str]:
    lines = ["", title, f"  {label:<26}{'labeled':>8}{'confirmed':>11}{'dismissed':>11}  confirm rate (95% CI)"]
    for name, bucket in _bucket_rows(buckets):
        lines.append(
            f"  {name:<26}{bucket.labeled:>8}{bucket.confirmed:>11}{bucket.dismissed:>11}  {_pct(bucket.confirm_rate)}"
        )
    return lines


def render_table(report: ScoreReport, project_count: int) -> str:
    c = report.counts
    lines = [
        f"Triage accuracy report ({project_count} project{'' if project_count == 1 else 's'})",
        "",
        f"Findings: {c['total']} total | {c['human_labeled']} human-labeled "
        f"({report.confirmed} confirmed, {report.dismissed} dismissed) | "
        f"{c['auto_rule']} auto-confirmed (excluded) | {c['unlabeled']} unlabeled",
    ]
    if not report.labeled:
        lines += ["", "No human-labeled findings yet -- confirm or dismiss some findings in the "
                      "review screens, then run this again."]
    else:
        lines += _bucket_table("By pipeline verification status", "verification", report.by_verification)
        lines += _bucket_table("By quote-grounding status", "grounding", report.by_grounding)
        lines += _bucket_table("By indicator", "indicator", report.by_indicator)
        lines += [
            "",
            "Pipeline flags (overstated / unsupported) as a predictor of analyst dismissal",
            f"  precision: {report.flag_precision.k}/{report.flag_precision.n} of flagged findings were "
            f"dismissed = {_pct(report.flag_precision)}",
            f"  recall:    {report.flag_recall.k}/{report.flag_recall.n} of dismissed findings had been "
            f"flagged = {_pct(report.flag_recall)}",
        ]
    lines += ["", "Read with care:"] + [f"  - {caveat}" for caveat in CAVEATS]
    return "\n".join(lines)


def _rate_json(rate: Rate) -> dict:
    interval = rate.interval
    return {
        "k": rate.k, "n": rate.n, "rate": rate.value,
        "ci_low": interval[0] if interval else None, "ci_high": interval[1] if interval else None,
    }


def _buckets_json(buckets: dict[str, Bucket]) -> dict:
    return {
        name: {"labeled": b.labeled, "confirmed": b.confirmed, "dismissed": b.dismissed,
               "confirm_rate": _rate_json(b.confirm_rate)}
        for name, b in _bucket_rows(buckets)
    }


def render_json(report: ScoreReport, project_count: int) -> str:
    return json.dumps({
        "projects": project_count,
        "counts": report.counts,
        "labeled": report.labeled, "confirmed": report.confirmed, "dismissed": report.dismissed,
        "by_verification": _buckets_json(report.by_verification),
        "by_grounding": _buckets_json(report.by_grounding),
        "by_indicator": _buckets_json(report.by_indicator),
        "flag_precision": _rate_json(report.flag_precision),
        "flag_recall": _rate_json(report.flag_recall),
        "caveats": list(CAVEATS),
    }, indent=2)


def render_csv(report: ScoreReport, project_count: int) -> str:
    """One row per bucket. Free-text caveats are left out on purpose -- use --format
    table or json to see them; a CSV with prose rows is awkward to open in a sheet."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["dimension", "bucket", "labeled", "confirmed", "dismissed", "confirm_rate", "ci_low", "ci_high"])

    def emit(dimension: str, buckets: dict[str, Bucket]) -> None:
        for name, b in _bucket_rows(buckets):
            rate = b.confirm_rate
            lo, hi = rate.interval or (None, None)
            writer.writerow([dimension, name, b.labeled, b.confirmed, b.dismissed,
                             _fmt(rate.value), _fmt(lo), _fmt(hi)])

    emit("verification", report.by_verification)
    emit("grounding", report.by_grounding)
    emit("indicator", report.by_indicator)
    return out.getvalue()


def _fmt(value: float | None) -> str:
    return "" if value is None else f"{value:.4f}"
