"""Deterministically checks each datapoint's evidence_quote against the source text.

Ported from STIX_Generator's extraction/grounding.py. This is a cheap substring/fuzzy
check, not an LLM judge -- it catches quotes that were never in the report at all (the
clearest hallucination signal available without another API call), while a windowed
fuzzy fallback tolerates PDF-extraction noise (hyphenation, line-wrap whitespace)
without becoming a semantic judgment call. A quote that fails is flagged, not dropped:
Pass 2 verification (a separate, semantic check) is where "does the assessment actually
follow from this quote" gets judged.
"""

from difflib import SequenceMatcher

from triage.schema import Datapoint, ExtractionResult, GroundingStatus
from triage.text_normalize import normalize_for_matching

FUZZY_MATCH_THRESHOLD = 0.9


def _match_status(quote: str, normalized_text: str) -> tuple[GroundingStatus, float | None]:
    normalized_quote = normalize_for_matching(quote)
    if not normalized_quote:
        return GroundingStatus.NOT_FOUND, None
    if normalized_quote in normalized_text:
        return GroundingStatus.CONFIRMED, 1.0

    window = len(normalized_quote)
    if window == 0 or window > len(normalized_text):
        return GroundingStatus.NOT_FOUND, None

    # Anchor on the longest common substring between quote and text first, then score
    # exactly one window around it -- a blind fixed-step slide over the whole text can
    # straddle the true match (e.g. offset by a stray inserted character) and score
    # below threshold even though a correctly-anchored window would score >0.99.
    matcher = SequenceMatcher(None, normalized_text, normalized_quote)
    anchor_match = matcher.find_longest_match(0, len(normalized_text), 0, len(normalized_quote))
    if anchor_match.size == 0:
        return GroundingStatus.NOT_FOUND, None

    anchor = anchor_match.a - anchor_match.b
    start = max(0, min(anchor, len(normalized_text) - window))
    candidate = normalized_text[start : start + window]
    ratio = SequenceMatcher(None, normalized_quote, candidate).ratio()
    if ratio >= FUZZY_MATCH_THRESHOLD:
        return GroundingStatus.FUZZY_MATCH, ratio
    return GroundingStatus.NOT_FOUND, ratio


def check_grounding(quote: str, source_text: str) -> tuple[GroundingStatus, float | None]:
    """Returns (grounding_status, score) for one quote against one document's text."""
    normalized_text = normalize_for_matching(source_text)
    return _match_status(quote, normalized_text)


def verify_grounding(result: ExtractionResult, source_text: str) -> ExtractionResult:
    """Sets grounding_status (and an internal score, exposed via check_grounding) on
    every datapoint in result, in place, and returns it for chaining."""
    normalized_text = normalize_for_matching(source_text)
    for dp in result.datapoints:
        status, _score = _match_status(dp.evidence_quote, normalized_text)
        dp.grounding_status = status
    return result


def grounding_score(dp: Datapoint, source_text: str) -> float | None:
    """Convenience for callers (e.g. the pipeline, when persisting to SQLite) that
    want the numeric score alongside the status already set on the datapoint."""
    _status, score = check_grounding(dp.evidence_quote, source_text)
    return score
