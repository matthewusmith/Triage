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
