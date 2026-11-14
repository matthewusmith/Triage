"""Pass 4: the sourced roll-up report for one (entity, indicator) pair.

The model reads every non-dismissed finding for the indicator and writes a structured
report -- a bottom line, themed claims, conflicts, gaps and a timeline -- where every claim
cites finding ids. It never writes free-floating prose: a citation of an id it wasn't shown
is rejected (see schema.indicator_report_parser), and everything the analyst can verify
(quote, outlet, dates, verdicts) is looked up from the findings themselves at read time,
not copied into the report.

Confidence is deliberately not left to the model alone. Each claim's displayed confidence
is the lower of what the model said and a ceiling computed here from the evidence it cites
(see score_claim), recomputed whenever the report is read -- so confirming findings raises
the badges without a new model call.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from triage.config import ProjectConfig
from triage.db.store import TriageStore
from triage.llm.client import request_with_retries
from triage.llm.prompts import build_report_system_prompt, build_report_tool, build_report_user_message
from triage.report_info import report_info
from triage.schema import IndicatorReportResult, indicator_report_parser

LEVELS = ["low", "medium", "high"]
FLAGGED = ("overstated", "unsupported")
REPORT_MIN_TOKENS = 8192


# --- evidence -------------------------------------------------------------------------


def gather_evidence(
    store: TriageStore, entity_name: str, indicator_name: str, info_cache: dict | None = None
) -> list[dict]:
    """Every finding for the indicator that the analyst hasn't dismissed, with its source.
    info_cache (document id -> report header info) saves re-reading a report's file for
    each of its findings, and lets a caller share the reads across several indicators."""
    cache = info_cache if info_cache is not None else {}
    evidence = []
    for r in store.datapoints_with_review(entity=entity_name, indicator=indicator_name):
        if r["review_status"] == "dismissed":
            continue
        if r["document_id"] not in cache:
            cache[r["document_id"]] = report_info(r["filepath"], r["filename"])
        info = cache[r["document_id"]]
        evidence.append({
            "id": r["id"],
            "document_id": r["document_id"],
            "filename": r["filename"],
            "title": info["title"],
            "outlet": info["outlet"],
            "published": info["published"],
            "event_date": r["event_date"] or "",
            "assessment": r["assessment"],
            "evidence_quote": r["evidence_quote"],
            "grounding_status": r["grounding_status"],
            "verification_status": r["verification_status"],
            "verification_note": r["verification_note"] or "",
            "review_status": r["review_status"],
        })
    return evidence


def evidence_hash(evidence: list[dict]) -> str:
    """Fingerprint of what a report was written from. Changes when a finding is added,
    dismissed, re-verified or re-dated -- not when one is merely confirmed, because a
    confirmation changes how much to trust the report, not what it should say."""
    parts = sorted(f"{f['id']}:{f['verification_status']}:{f['event_date']}" for f in evidence)
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


# --- confidence -----------------------------------------------------------------------


def is_strong(f: dict) -> bool:
    """Evidence worth leaning on: the analyst confirmed it, or the quote is really in the
    source and the fact-check found the assessment fair."""
    if f["review_status"] == "confirmed":
        return True
    return f["verification_status"] == "supported" and f["grounding_status"] in ("confirmed", "fuzzy_match")


def _source_key(f: dict) -> str:
    # A report without a recognizable outlet (an upload) counts as its own source.
    return f["outlet"] or f["filename"]


def score_claim(model_level: str, finding_ids: list[int], evidence_by_id: dict[int, dict]) -> dict:
    """The confidence to display for a claim, and the evidence behind it.

    Ceiling: no strong evidence -> low; strong evidence from one outlet -> medium; from two
    or more independent outlets -> high, unless a cited finding is flagged by the fact-check
    (and not confirmed by the analyst), which holds it at medium. The model may go lower
    than the ceiling, never higher."""
    cited = [evidence_by_id[i] for i in finding_ids if i in evidence_by_id]
    strong = [f for f in cited if is_strong(f)]
    flagged = [f for f in cited if f["verification_status"] in FLAGGED and f["review_status"] != "confirmed"]
    confirmed = [f for f in cited if f["review_status"] == "confirmed"]
    strong_sources = {_source_key(f) for f in strong}

    if not strong:
        ceiling, reason = "low", "None of the cited findings is both verified and grounded in its source, or confirmed by you."
    elif len(strong_sources) < 2:
        ceiling, reason = "medium", "The verified evidence comes from a single outlet."
    elif flagged:
        ceiling, reason = "medium", "A cited finding was flagged by the fact-check."
    else:
        ceiling, reason = "high", ""

    effective = LEVELS[min(LEVELS.index(model_level), LEVELS.index(ceiling))]
    return {
        "confidence": effective,
        "model_confidence": model_level,
        "capped": effective != model_level,
        "cap_reason": reason if effective != model_level else "",
        "basis": {
            "total": len(cited),
            "sources": len({_source_key(f) for f in cited}),
            "strong": len(strong),
            "strong_sources": len(strong_sources),
            "flagged": len(flagged),
            "confirmed": len(confirmed),
        },
    }


# --- generation -----------------------------------------------------------------------


def generate_indicator_report(
    config: ProjectConfig, store: TriageStore, client, entity_name: str, indicator_name: str
):
    """Writes (or rewrites) the report for one indicator and stores it. Returns the LLM
    usage. Raises ValueError when there are no findings to write from, and
    LLMCallFailure when the model can't produce a valid report after retries."""
    evidence = gather_evidence(store, entity_name, indicator_name)
    if not evidence:
        raise ValueError(f"No findings for {indicator_name!r} to write a report from.")

    entity = next((e for e in config.entities if e.name == entity_name), None)
    indicator = next((i for i in config.indicators if i.name == indicator_name), None)
    messages = [{
        "role": "user",
        "content": build_report_user_message(
            entity_name,
            entity.aliases if entity else [],
            indicator_name.replace("_", " "),
            indicator.description if indicator else "",
            evidence,
        ),
    }]
    result, usage = request_with_retries(
        client,
        model=config.model.name,
        system=build_report_system_prompt(),
        messages=messages,
        tool=build_report_tool(),
        parse=indicator_report_parser({f["id"] for f in evidence}),
        label=f"report:{entity_name}:{indicator_name}",
        base_max_tokens=max(config.model.base_max_tokens, REPORT_MIN_TOKENS),
    )
    store.set_indicator_report(
        entity_name, indicator_name, json.dumps(result.model_dump(mode="json")),
        evidence_hash(evidence), config.model.name,
    )
    store.log_llm_call(None, "report", usage)
    return usage


# --- read side ------------------------------------------------------------------------


def _claim_view(claim: dict, evidence_by_id: dict[int, dict]) -> dict:
    ids = [i for i in claim["finding_ids"] if i in evidence_by_id]
    return {
        "text": claim["text"],
        "finding_ids": ids,
        "confidence_reason": claim.get("confidence_reason", ""),
        **score_claim(claim["confidence"], ids, evidence_by_id),
    }


def _memo_sections(stored_sections: list[dict]) -> list[dict]:
    """Sections as {heading, claim, support}. A report stored before the memo format held
    several claims per section; each of those becomes a section of its own, with no bullets,
    so an older report still renders until it is next regenerated."""
    out = []
    for s in stored_sections:
        if "claim" in s:
            out.append(s)
        else:
            out.extend({"heading": s["heading"], "claim": c, "support": []} for c in s["claims"])
    return out


def _section_view(section: dict, evidence_by_id: dict[int, dict]) -> dict:
    """The paragraph is scored on every finding it or its bullets cite: a bullet is part of
    what the paragraph rests on, so it must be part of what the confidence is computed from."""
    support = [
        {"text": p["text"], "finding_ids": [i for i in p["finding_ids"] if i in evidence_by_id]}
        for p in section.get("support", [])
    ]
    claim = dict(section["claim"])
    own = [i for i in claim["finding_ids"] if i in evidence_by_id]
    scored_on = list(dict.fromkeys(own + [i for p in support for i in p["finding_ids"]]))
    view = _claim_view({**claim, "finding_ids": scored_on}, evidence_by_id)
    view["finding_ids"] = own  # only what the paragraph itself cites is shown beside it
    return {"heading": section["heading"], "claim": view, "support": support}


def _event_date_for(ids: list[int], evidence_by_id: dict[int, dict]) -> str:
    dates = [evidence_by_id[i]["event_date"] for i in ids if i in evidence_by_id and evidence_by_id[i]["event_date"]]
    return min(dates) if dates else ""


def build_report_view(stored: dict, evidence_by_id: dict[int, dict]) -> dict:
    """The stored claims, joined to the current state of the findings they cite. A cited
    finding the analyst has since dismissed simply drops out (and the report reads as
    stale); a claim left with no evidence scores low."""
    bottom_line = _claim_view(stored["bottom_line"], evidence_by_id)
    sections = [_section_view(s, evidence_by_id) for s in _memo_sections(stored["sections"])]
    conflicts = [
        {"text": c["text"], "finding_ids": [i for i in c["finding_ids"] if i in evidence_by_id]}
        for c in stored.get("conflicts", [])
    ]
    timeline = []
    for ev in stored.get("timeline", []):
        ids = [i for i in ev["finding_ids"] if i in evidence_by_id]
        if ids:
            timeline.append({"label": ev["label"], "finding_ids": ids, "date": _event_date_for(ids, evidence_by_id)})
    # Dated events in order, then the ones whose reports don't say when.
    timeline.sort(key=lambda e: (e["date"] == "", e["date"]))

    claims = [bottom_line] + [s["claim"] for s in sections]
    tally = {level: sum(1 for c in claims if c["confidence"] == level) for level in LEVELS}

    order: list[int] = []

    def note(ids: list[int]) -> None:
        for i in ids:
            if i not in order:
                order.append(i)

    note(bottom_line["finding_ids"])
    for s in sections:
        note(s["claim"]["finding_ids"])
        for point in s["support"]:
            note(point["finding_ids"])
    for c in conflicts:
        note(c["finding_ids"])
    for e in timeline:
        note(e["finding_ids"])

    return {
        "bottom_line": bottom_line,
        "sections": sections,
        "conflicts": conflicts,
        "gaps": stored.get("gaps", []),
        "timeline": timeline,
        "tally": tally,
        "citation_order": order,
        "uncited_ids": [i for i in evidence_by_id if i not in order],
    }


def load_report_payload(
    store: TriageStore, entity_name: str, indicator_name: str, info_cache: dict | None = None
) -> dict:
    """Everything the Overview needs to draw one indicator's report: the report (if one
    has been written), whether it is stale, and the findings it cites."""
    evidence = gather_evidence(store, entity_name, indicator_name, info_cache)
    evidence_by_id = {f["id"]: f for f in evidence}
    row = store.get_indicator_report(entity_name, indicator_name)

    payload: dict[str, Any] = {
        "state": "none",
        "stale": False,
        "generated_at": None,
        "model_version": None,
        "finding_count": len(evidence),
        "undated_count": store.count_undated_datapoints(entity_name, indicator_name),
        "report": None,
        "confidence": None,
        "evidence": {str(i): f for i, f in evidence_by_id.items()},
    }
    if row is None:
        return payload

    view = build_report_view(json.loads(row["report_json"]), evidence_by_id)
    payload.update({
        "state": "ready",
        "stale": row["datapoint_hash"] != evidence_hash(evidence),
        "generated_at": row["generated_at"],
        "model_version": row["model_version"],
        "report": view,
        "confidence": view["bottom_line"]["confidence"],
    })
    return payload
