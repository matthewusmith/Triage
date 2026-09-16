"""Per-project configuration: the researcher's entity/indicator taxonomy.

Deliberately open-ended — nothing here assumes any particular number or kind of
entity/indicator. A project with 2 indicators and one with 20 both load through the
same ProjectConfig and drive the same dynamically-generated tool schemas (see
triage.llm.prompts).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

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


def load_project_config(path: Path) -> ProjectConfig:
    path = Path(path)
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return ProjectConfig.model_validate(raw)
