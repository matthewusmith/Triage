"""Deterministic safety net alongside Pass 0's LLM relevance judgment.

A plain case-insensitive substring scan for each entity's name/aliases in the document
text. This does NOT replace the LLM's relevance call -- the LLM understands context,
paraphrase, and indicator relevance that a substring scan can't. It exists to catch the
opposite failure: the LLM says an entity isn't mentioned when its name is sitting right
there in the text. Where the two disagree, both are surfaced (`scan_llm_disagreement`)
for the researcher to check, rather than silently trusting either signal.
"""

from __future__ import annotations

from dataclasses import dataclass

from triage.config import ProjectConfig


@dataclass
class EntityScanHit:
    entity_name: str
    found: bool
    matched_terms: list[str]


def scan_for_entities(text: str, config: ProjectConfig) -> dict[str, EntityScanHit]:
    """Returns entity_name -> EntityScanHit for every entity in the project."""
    lowered = text.lower()
    hits: dict[str, EntityScanHit] = {}
    for entity in config.entities:
        terms = [entity.name, *entity.aliases]
        matched = [t for t in terms if t.strip() and t.lower() in lowered]
        hits[entity.name] = EntityScanHit(
            entity_name=entity.name, found=bool(matched), matched_terms=matched
        )
    return hits


def disagreement(scan_hit: EntityScanHit, llm_says_mentioned: bool) -> bool:
    """True when the deterministic scan found the entity's name/alias in the text but
    the LLM's relevance call said it wasn't mentioned -- the one direction of
    disagreement worth flagging (the reverse, LLM finds a contextual/paraphrased
    mention the scan can't, is expected and not a problem)."""
    return scan_hit.found and not llm_says_mentioned
