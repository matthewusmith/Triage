"""Per-project configuration: the researcher's entity/indicator taxonomy.

Deliberately open-ended — nothing here assumes any particular number or kind of
entity/indicator. A project with 2 indicators and one with 20 both load through the
same ProjectConfig and drive the same dynamically-generated tool schemas (see
triage.llm.prompts).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from triage.env import load_env

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*$")


class EntityDef(BaseModel):
    name: str
    aliases: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _name_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("entity name must not be empty")
        return v


class IndicatorDef(BaseModel):
    name: str
    description: str

    @field_validator("name")
    @classmethod
    def _name_is_identifier(cls, v: str) -> str:
        if not _IDENTIFIER_RE.match(v):
            raise ValueError(
                f"indicator name {v!r} must be identifier-safe "
                "(start with a letter, then letters/digits/underscore only) "
                "since it becomes a JSON-schema enum value and a CSV column key"
            )
        return v

    @field_validator("description")
    @classmethod
    def _description_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("indicator description must not be empty")
        return v


class ModelConfig(BaseModel):
    name: str = "claude-sonnet-5"
    base_max_tokens: int = 4096
    # Concurrent LLM calls in flight per pipeline pass -- this is rate-limit headroom
    # for this API key, not a tuned value (no real load-test data yet). An analyst
    # hitting 429s under sustained load should lower it in project.yaml.
    max_concurrency: int = 8


class ProjectConfig(BaseModel):
    name: str
    description: str = ""
    entities: list[EntityDef]
    indicators: list[IndicatorDef]
    model: ModelConfig = Field(default_factory=ModelConfig)
    # Off by default: every report goes to the model for its relevance call. Turn on to
    # skip the call for any report whose text contains none of an entity's name/aliases
    # verbatim -- a cost saver for very large batches, at the price of silently missing
    # reports that use a variant spelling ("Hezbollah" vs "Lebanese Hezbollah"). Skipped
    # reports are always recorded and listed under "Not used" on the Findings tab, never dropped.
    keyword_prefilter: bool = False

    @model_validator(mode="after")
    def _check_non_empty_and_unique(self) -> "ProjectConfig":
        if not self.entities:
            raise ValueError("project must define at least one entity")
        if not self.indicators:
            raise ValueError("project must define at least one indicator")

        entity_names = [e.name for e in self.entities]
        if len(entity_names) != len(set(entity_names)):
            dupes = sorted({n for n in entity_names if entity_names.count(n) > 1})
            raise ValueError(f"duplicate entity name(s): {dupes}")

        indicator_names = [i.name for i in self.indicators]
        if len(indicator_names) != len(set(indicator_names)):
            dupes = sorted({n for n in indicator_names if indicator_names.count(n) > 1})
            raise ValueError(f"duplicate indicator name(s): {dupes}")

        return self

    def entity_names(self) -> list[str]:
        return [e.name for e in self.entities]

    def indicator_names(self) -> list[str]:
        return [i.name for i in self.indicators]

    def config_hash(self) -> str:
        """Stable hash of the taxonomy, stored on every DB row for provenance."""
        payload = {
            "entities": [e.model_dump() for e in self.entities],
            "indicators": [i.model_dump() for i in self.indicators],
        }
        blob = json.dumps(payload, sort_keys=True).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()[:16]


def _positive_int_from_env(name: str) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"{name} must be a whole number of at least 1, got {raw!r}")
    return value


_TRUE_WORDS = {"1", "true", "yes", "on"}
_FALSE_WORDS = {"0", "false", "no", "off"}


def _bool_from_env(name: str) -> bool | None:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return None
    if raw in _TRUE_WORDS:
        return True
    if raw in _FALSE_WORDS:
        return False
    raise ValueError(f"{name} must be one of 1/true/yes/on or 0/false/no/off, got {raw!r}")


def load_project_config(path: Path) -> ProjectConfig:
    """Loads project.yaml, then applies the TRIAGE_MODEL / TRIAGE_MAX_CONCURRENCY /
    TRIAGE_KEYWORD_PREFILTER environment overrides (from the shell or .env) on top. The
    override is applied here, not by editing project.yaml, because the web app
    regenerates project.yaml with a fixed model on every search -- and applying it at
    load time means the value the pipeline records as each row's model_version is the
    model that actually ran. None of these settings is part of config_hash(), so
    switching models doesn't change a project's taxonomy hash."""
    path = Path(path)
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    config = ProjectConfig.model_validate(raw)

    load_env()
    model_override = os.environ.get("TRIAGE_MODEL", "").strip()
    if model_override:
        config.model.name = model_override
    concurrency_override = _positive_int_from_env("TRIAGE_MAX_CONCURRENCY")
    if concurrency_override is not None:
        config.model.max_concurrency = concurrency_override
    prefilter_override = _bool_from_env("TRIAGE_KEYWORD_PREFILTER")
    if prefilter_override is not None:
        config.keyword_prefilter = prefilter_override
    return config
