"""Pydantic models for the three pipeline passes' LLM outputs.

Mirrors STIX_Generator's pattern of a strict Pydantic model per tool-use response,
validated after parsing (not just against the JSON schema) so a schema-valid but
semantically-wrong response (e.g. an index that doesn't exist) becomes a retryable
error rather than silently corrupting data.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator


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


class Datapoint(BaseModel):
    entity_name: str
    indicator_name: str
    assessment: str = Field(description="1-3 sentence interpretive finding.")
    evidence_quote: str = Field(
        description="A short verbatim quote (<=25 words) copied exactly from the report."
    )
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


# --- Pass 3: indicator roll-up summary ------------------------------------------------


class IndicatorSummaryResult(BaseModel):
    summary: str = Field(description="1-2 sentence roll-up of the given findings, in plain prose.")
