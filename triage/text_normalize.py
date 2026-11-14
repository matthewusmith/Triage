"""Shared text normalization for matching an evidence_quote against source text.

Adapted from STIX_Generator's text_normalize.py, with the cyber-specific "defanging"
patterns (hxxp, [.]) dropped -- those are meaningless noise for press reports and
literature. What's kept is domain-free: smart-quote/dash straightening, unicode
normalization, and whitespace collapsing, all of which show up in any PDF-extracted
or copy-pasted text regardless of subject matter.
"""

import re
import unicodedata

_SMART_QUOTES = {
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-",
}


def normalize_for_matching(text: str) -> str:
    """Lowercase, straighten quotes/dashes, and collapse whitespace."""
    result = unicodedata.normalize("NFKC", text)
    for smart, plain in _SMART_QUOTES.items():
        result = result.replace(smart, plain)
    result = result.lower()
    result = re.sub(r"\s+", " ", result).strip()
    return result


def normalize_with_offsets(text: str) -> tuple[str, list[int]]:
    """normalize_for_matching, plus for every character of the result the index in `text` it
    came from -- so a match found in normalized text can be mapped back onto the original.
    Normalizes character by character, which agrees with normalize_for_matching for ordinary
    text (it can differ only for sequences NFKC combines across characters)."""
    out: list[str] = []
    origin: list[int] = []
    pending_space_at: int | None = None  # a whitespace run not yet written; leading/trailing runs never are
    for i, ch in enumerate(text):
        piece = unicodedata.normalize("NFKC", ch)
        for smart, plain in _SMART_QUOTES.items():
            piece = piece.replace(smart, plain)
        for c in piece.lower():
            if c.isspace():
                if out and pending_space_at is None:
                    pending_space_at = i
                continue
            if pending_space_at is not None:
                out.append(" ")
                origin.append(pending_space_at)
                pending_space_at = None
            out.append(c)
            origin.append(i)
    return "".join(out), origin
