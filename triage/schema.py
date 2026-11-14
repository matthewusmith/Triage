"""Pydantic models for the three pipeline passes' LLM outputs.

Mirrors STIX_Generator's pattern of a strict Pydantic model per tool-use response,
validated after parsing (not just against the JSON schema) so a schema-valid but
semantically-wrong response (e.g. an index that doesn't exist) becomes a retryable
error rather than silently corrupting data.
"""

from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class GroundingStatus(str, Enum):
    PENDING = "pending"  # model's own placeholder; overwritten by the deterministic check
    CONFIRMED = "confirmed"  # exact/normalized substring match
    FUZZY_MATCH = "fuzzy_match"  # anchored difflib match >= threshold
    NOT_FOUND = "not_found"  # no match -- likely hallucinated quote


class VerificationStatus(str, Enum):
    PENDING = "pending"  # not yet run through Pass 2
    SUPPORTED = "supported"
    OVERSTATED = "overstated"  # quote is real but the assessment claims more than it shows
    UNSUPPORTED = "unsupported"  # assessment doesn't follow from the quote at all


# --- Pass 0: relevance -------------------------------------------------------------


class EntityMention(BaseModel):
    entity_name: str
    mentioned: bool
    indicators_touched: list[str] = Field(default_factory=list)
    reason: str = Field(description="One-line reason, <=40 words.")


class RelevanceResult(BaseModel):
    document_relevant: bool
    entities: list[EntityMention] = Field(default_factory=list)


def relevance_result_parser(entity_names: list[str], indicator_names: list[str]):
    """Returns a parse function that rejects entity/indicator names outside the
    project's taxonomy, so the retry loop makes the model correct off-vocabulary
    values rather than silently persisting them."""
    known_entities = set(entity_names)
    known_indicators = set(indicator_names)

    def parse(payload: dict) -> RelevanceResult:
        result = RelevanceResult.model_validate(payload)
        problems: list[str] = []
        for mention in result.entities:
            if mention.entity_name not in known_entities:
                problems.append(f"unknown entity_name {mention.entity_name!r}")
            unknown = [i for i in mention.indicators_touched if i not in known_indicators]
            if unknown:
                problems.append(
                    f"entity {mention.entity_name!r} has unknown indicator(s) {unknown}"
                )
        if problems:
            raise ValueError("; ".join(problems))
        return result

    return parse


# --- Pass 1: extraction -------------------------------------------------------------

_EVENT_DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


def validate_event_date(value: str) -> str:
    """'' (not stated) or a real calendar date at year, month or day precision --
    YYYY, YYYY-MM or YYYY-MM-DD. Rejecting anything else (e.g. 'last Tuesday', or
    2026-02-31) makes the retry loop send the model back to fix it."""
    value = (value or "").strip()
    if not value:
        return ""
    if not _EVENT_DATE_RE.match(value):
        raise ValueError(f"event_date {value!r} must be '', YYYY, YYYY-MM or YYYY-MM-DD")
    parts = [int(p) for p in value.split("-")]
    date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
    return value


class Datapoint(BaseModel):
    entity_name: str
    indicator_name: str
    assessment: str = Field(description="1-3 sentence interpretive finding.")
    evidence_quote: str = Field(
        description="A short verbatim quote (<=25 words) copied exactly from the report."
    )
    event_date: str = Field(
        default="",
        description="When the described event happened (YYYY, YYYY-MM or YYYY-MM-DD), not when it was "
        "reported; '' if the report doesn't say.",
    )

    @field_validator("event_date")
    @classmethod
    def _check_event_date(cls, v: str) -> str:
        return validate_event_date(v)

    grounding_status: GroundingStatus = GroundingStatus.PENDING
    verification_status: VerificationStatus = VerificationStatus.PENDING
    verification_note: str = ""


class ExtractionResult(BaseModel):
    datapoints: list[Datapoint] = Field(default_factory=list)


def extraction_result_parser(entity_names: list[str], indicator_names: list[str]):
    known_entities = set(entity_names)
    known_indicators = set(indicator_names)

    def parse(payload: dict) -> ExtractionResult:
        result = ExtractionResult.model_validate(payload)
        problems: list[str] = []
        for dp in result.datapoints:
            if dp.entity_name not in known_entities:
                problems.append(f"unknown entity_name {dp.entity_name!r}")
            if dp.indicator_name not in known_indicators:
                problems.append(f"unknown indicator_name {dp.indicator_name!r}")
        if problems:
            raise ValueError("; ".join(problems))
        return result

    return parse


# --- Pass 2: verification -----------------------------------------------------------


class DatapointVerdict(BaseModel):
    index: int = Field(description="0-based index into the numbered datapoint list provided.")
    verdict: VerificationStatus
    note: str = Field(
        default="",
        description="Required when verdict is not 'supported': briefly explain the mismatch.",
    )

    @model_validator(mode="after")
    def _check_note_required(self) -> "DatapointVerdict":
        if self.verdict == VerificationStatus.PENDING:
            raise ValueError("verdict must not be 'pending' -- that is the pre-verification placeholder")
        if self.verdict != VerificationStatus.SUPPORTED and not self.note.strip():
            raise ValueError(f"index {self.index}: verdict {self.verdict.value!r} requires a note")
        return self


class VerificationResult(BaseModel):
    verdicts: list[DatapointVerdict] = Field(default_factory=list)


def verification_result_parser(num_datapoints: int):
    """Rejects out-of-range or duplicate indices so every datapoint gets exactly one
    verdict, mirroring STIX's VerificationResult._check_verdicts."""

    def parse(payload: dict) -> VerificationResult:
        result = VerificationResult.model_validate(payload)
        seen: set[int] = set()
        problems: list[str] = []
        for v in result.verdicts:
            if not (0 <= v.index < num_datapoints):
                problems.append(f"index {v.index} out of range (0..{num_datapoints - 1})")
            if v.index in seen:
                problems.append(f"index {v.index} judged more than once")
            seen.add(v.index)
        missing = set(range(num_datapoints)) - seen
        if missing:
            problems.append(f"missing verdict(s) for index(es) {sorted(missing)}")
        if problems:
            raise ValueError("; ".join(problems))
        return result

    return parse


# --- Dating backfill: event dates for findings extracted before the field existed -------


class DatapointDate(BaseModel):
    index: int = Field(description="0-based index into the numbered finding list provided.")
    event_date: str = Field(default="", description="YYYY, YYYY-MM, YYYY-MM-DD, or '' if the report doesn't say.")

    @field_validator("event_date")
    @classmethod
    def _check_event_date(cls, v: str) -> str:
        return validate_event_date(v)


class DatingResult(BaseModel):
    dates: list[DatapointDate] = Field(default_factory=list)


def dating_result_parser(num_datapoints: int):
    """Every finding gets exactly one answer ('' is an answer: 'the report doesn't say')."""

    def parse(payload: dict) -> DatingResult:
        result = DatingResult.model_validate(payload)
        seen: set[int] = set()
        problems: list[str] = []
        for d in result.dates:
            if not (0 <= d.index < num_datapoints):
                problems.append(f"index {d.index} out of range (0..{num_datapoints - 1})")
            if d.index in seen:
                problems.append(f"index {d.index} answered more than once")
            seen.add(d.index)
        missing = set(range(num_datapoints)) - seen
        if missing:
            problems.append(f"missing answer(s) for index(es) {sorted(missing)}")
        if problems:
            raise ValueError("; ".join(problems))
        return result

    return parse


# --- Pass 3: indicator roll-up summary ------------------------------------------------


class IndicatorSummaryResult(BaseModel):
    summary: str = Field(description="1-2 sentence roll-up of the given findings, in plain prose.")


# --- Pass 4: sourced indicator report ---------------------------------------------------

ConfidenceLevel = Literal["high", "medium", "low"]


class ReportClaim(BaseModel):
    text: str = Field(description="One or two sentences. Says no more than the cited findings say.")
    finding_ids: list[int] = Field(min_length=1, description="Ids of the findings that support this claim.")
    confidence: ConfidenceLevel
    confidence_reason: str = Field(description="One short sentence on why this confidence level.")


MAX_SUPPORT_POINTS = 4


class SupportPoint(BaseModel):
    text: str = Field(description="One sentence stating a specific fact, figure or detail from the cited findings.")
    finding_ids: list[int] = Field(min_length=1)


class ReportSection(BaseModel):
    """One claim, memo-style: a short declarative heading, a paragraph that makes the claim
    (with its own confidence), and at most MAX_SUPPORT_POINTS bullets of supporting evidence."""

    heading: str = Field(description="A short declarative headline for the claim, <=10 words.")
    claim: ReportClaim
    support: list[SupportPoint] = Field(default_factory=list, max_length=MAX_SUPPORT_POINTS)


class ReportConflict(BaseModel):
    text: str = Field(description="What the sources disagree about, stated neutrally.")
    finding_ids: list[int] = Field(min_length=2)


class ReportTimelineEvent(BaseModel):
    label: str = Field(description="A short (<=12 words) description of one event. No date -- the system adds it.")
    finding_ids: list[int] = Field(min_length=1)


class IndicatorReportResult(BaseModel):
    bottom_line: ReportClaim
    sections: list[ReportSection] = Field(min_length=1)
    conflicts: list[ReportConflict] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    timeline: list[ReportTimelineEvent] = Field(default_factory=list)

    def all_cited_ids(self) -> list[int]:
        ids = list(self.bottom_line.finding_ids)
        for section in self.sections:
            ids.extend(section.claim.finding_ids)
            for point in section.support:
                ids.extend(point.finding_ids)
        for conflict in self.conflicts:
            ids.extend(conflict.finding_ids)
        for event in self.timeline:
            ids.extend(event.finding_ids)
        return ids


def indicator_report_parser(valid_ids: set[int]):
    """Rejects any citation of a finding id the model wasn't shown, so the retry loop
    makes it fix a made-up reference rather than persisting a claim that points at
    nothing."""

    def parse(payload: dict) -> IndicatorReportResult:
        result = IndicatorReportResult.model_validate(payload)
        unknown = sorted({i for i in result.all_cited_ids() if i not in valid_ids})
        if unknown:
            raise ValueError(f"cited finding id(s) {unknown} were not in the findings provided")
        return result

    return parse
