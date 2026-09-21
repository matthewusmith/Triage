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


# --- environment overrides (how Triage is pointed at a local model) ------------------


def test_triage_model_env_var_overrides_the_yaml_model(monkeypatch):
    monkeypatch.setenv("TRIAGE_MODEL", "google/gemma-4-12b-qat")
    assert load_project_config(FIXTURE).model.name == "google/gemma-4-12b-qat"


def test_max_concurrency_env_var_overrides_the_default(monkeypatch):
    monkeypatch.setenv("TRIAGE_MAX_CONCURRENCY", "4")
    assert load_project_config(FIXTURE).model.max_concurrency == 4


def test_blank_env_overrides_are_ignored(monkeypatch):
    # An empty `TRIAGE_MODEL=` line in .env (e.g. copied from .env.example) must not
    # blank out the model name.
    monkeypatch.setenv("TRIAGE_MODEL", "  ")
    monkeypatch.setenv("TRIAGE_MAX_CONCURRENCY", "")
    config = load_project_config(FIXTURE)
    assert config.model.name == "claude-sonnet-5"
    assert config.model.max_concurrency == 8


@pytest.mark.parametrize("bad", ["0", "-2", "many", "2.5"])
def test_invalid_max_concurrency_is_rejected_loudly(monkeypatch, bad):
    monkeypatch.setenv("TRIAGE_MAX_CONCURRENCY", bad)
    with pytest.raises(ValueError, match="TRIAGE_MAX_CONCURRENCY"):
        load_project_config(FIXTURE)


def test_switching_models_does_not_change_the_taxonomy_hash(monkeypatch):
    before = load_project_config(FIXTURE).config_hash()
    monkeypatch.setenv("TRIAGE_MODEL", "google/gemma-4-12b-qat")
    assert load_project_config(FIXTURE).config_hash() == before


def test_keyword_prefilter_is_off_unless_a_project_asks_for_it():
    config = ProjectConfig(
        name="x", entities=[{"name": "A"}], indicators=[{"name": "ind", "description": "d"}],
    )
    assert config.keyword_prefilter is False


@pytest.mark.parametrize("word,expected", [("1", True), ("true", True), ("Yes", True), ("ON", True),
                                           ("0", False), ("false", False), ("no", False), ("off", False)])
def test_prefilter_env_override_accepts_the_usual_boolean_words(monkeypatch, word, expected):
    # The fixture project opts in (true), so False here proves the env var wins over the file.
    monkeypatch.setenv("TRIAGE_KEYWORD_PREFILTER", word)
    assert load_project_config(FIXTURE).keyword_prefilter is expected


def test_blank_prefilter_env_var_leaves_the_project_setting_alone(monkeypatch):
    monkeypatch.setenv("TRIAGE_KEYWORD_PREFILTER", "")
    assert load_project_config(FIXTURE).keyword_prefilter is True


def test_an_unrecognised_prefilter_env_value_is_rejected_loudly(monkeypatch):
    monkeypatch.setenv("TRIAGE_KEYWORD_PREFILTER", "maybe")
    with pytest.raises(ValueError, match="TRIAGE_KEYWORD_PREFILTER"):
        load_project_config(FIXTURE)


def test_the_prefilter_setting_is_not_part_of_the_taxonomy_hash(monkeypatch):
    before = load_project_config(FIXTURE).config_hash()
    monkeypatch.setenv("TRIAGE_KEYWORD_PREFILTER", "false")
    assert load_project_config(FIXTURE).config_hash() == before
