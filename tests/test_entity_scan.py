from pathlib import Path

from triage.config import load_project_config
from triage.entity_scan import disagreement, scan_for_entities

FIXTURE = Path(__file__).parent / "fixtures" / "sample_project" / "project.yaml"


def test_finds_canonical_name():
    config = load_project_config(FIXTURE)
    hits = scan_for_entities("Group Alpha lost funding.", config)
    assert hits["Group Alpha"].found
    assert "Group Alpha" in hits["Group Alpha"].matched_terms


def test_finds_alias():
    config = load_project_config(FIXTURE)
    hits = scan_for_entities("The Alpha Front issued a statement.", config)
    assert hits["Group Alpha"].found
    assert hits["Group Alpha"].matched_terms == ["Alpha Front"]


def test_neither_name_nor_alias_present():
    config = load_project_config(FIXTURE)
    hits = scan_for_entities("Nothing relevant here.", config)
    assert not hits["Group Alpha"].found
    assert not hits["Group Beta"].found


def test_disagreement_flagged_when_scan_finds_but_llm_says_no():
    config = load_project_config(FIXTURE)
    hits = scan_for_entities("Group Alpha lost funding.", config)
    assert disagreement(hits["Group Alpha"], llm_says_mentioned=False) is True
    assert disagreement(hits["Group Alpha"], llm_says_mentioned=True) is False


def test_no_disagreement_when_scan_finds_nothing():
    config = load_project_config(FIXTURE)
    hits = scan_for_entities("Nothing relevant here.", config)
    # LLM found a contextual mention the scan can't see -- not a disagreement.
    assert disagreement(hits["Group Alpha"], llm_says_mentioned=True) is False
    assert disagreement(hits["Group Alpha"], llm_says_mentioned=False) is False
