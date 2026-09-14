"""Maps a searched group to a project directory (the analyst never sees the word
"project"), and bridges the web UI's human-readable indicator labels to
project.yaml's identifier-safe indicator names (see triage.config.IndicatorDef)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

PROJECT_CONFIG_FILENAME = "project.yaml"
DB_FILENAME = "triage.db"

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def project_paths(project_dir: Path) -> tuple[Path, Path, Path]:
    root = Path(project_dir)
    return root / PROJECT_CONFIG_FILENAME, root / "reports", root / DB_FILENAME


def slugify_group_name(name: str) -> str:
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return slug or "group"


def slugify_indicator_name(label: str) -> str:
    slug = _SLUG_RE.sub("_", label.strip().lower()).strip("_")
    if not slug:
        slug = "indicator"
    if not slug[0].isalpha():
        slug = "i_" + slug
    return slug


def prettify_indicator_name(slug: str) -> str:
    words = slug.replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else slug


def ensure_project_dir(projects_root: Path, group_name: str) -> Path:
    project_dir = Path(projects_root) / slugify_group_name(group_name)
    (project_dir / "reports").mkdir(parents=True, exist_ok=True)
    (project_dir / "exports").mkdir(parents=True, exist_ok=True)
    return project_dir


def write_project_config(
    project_dir: Path, group_name: str, aliases: list[str], indicators: list[dict]
) -> None:
    """indicators: [{"name": <human label>, "description": <text>}, ...]. Indicator
    names are slugified for storage; the human label is recovered for display via
    prettify_indicator_name (round-trips for the ordinary case: spaces <-> underscores,
    first letter capitalized)."""
    config = {
        "name": group_name,
        "description": "",
        "entities": [{"name": group_name, "aliases": aliases}],
        "indicators": [
            {"name": slugify_indicator_name(ind["name"]), "description": ind["description"]}
            for ind in indicators
        ],
        "model": {"name": "claude-sonnet-5", "base_max_tokens": 4096},
    }
    config_path, _, _ = project_paths(project_dir)
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
