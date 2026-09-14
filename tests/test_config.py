from pathlib import Path

import pytest
from pydantic import ValidationError

from triage.config import ProjectConfig, load_project_config

FIXTURE = Path(__file__).parent / "fixtures" / "sample_project" / "project.yaml"


def test_loads_valid_config():
    config = load_project_config(FIXTURE)
    assert config.name == "Test Project"
    assert config.entity_names() == ["Group Alpha", "Group Beta"]
    assert config.indicator_names() == ["financial_health", "leadership"]
    assert config.model.name == "claude-sonnet-5"


def test_config_hash_stable():
    config = load_project_config(FIXTURE)
    assert config.config_hash() == load_project_config(FIXTURE).config_hash()


def test_rejects_duplicate_entity_names():
    with pytest.raises(ValidationError, match="duplicate entity name"):
        ProjectConfig(
            name="x",
            entities=[{"name": "A"}, {"name": "A"}],
            indicators=[{"name": "ind1", "description": "d"}],
        )


def test_rejects_duplicate_indicator_names():
    with pytest.raises(ValidationError, match="duplicate indicator name"):
        ProjectConfig(
            name="x",
            entities=[{"name": "A"}],
            indicators=[
                {"name": "ind1", "description": "d"},
                {"name": "ind1", "description": "d2"},
            ],
        )


def test_rejects_empty_entities():
    with pytest.raises(ValidationError, match="at least one entity"):
        ProjectConfig(name="x", entities=[], indicators=[{"name": "ind1", "description": "d"}])


def test_rejects_empty_indicators():
    with pytest.raises(ValidationError, match="at least one indicator"):
        ProjectConfig(name="x", entities=[{"name": "A"}], indicators=[])


def test_rejects_non_identifier_indicator_name():
    with pytest.raises(ValidationError, match="identifier-safe"):
        ProjectConfig(
            name="x",
            entities=[{"name": "A"}],
            indicators=[{"name": "not a valid name!", "description": "d"}],
        )
