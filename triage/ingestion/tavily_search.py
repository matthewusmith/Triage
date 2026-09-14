"""Tavily-backed news search: fetches coverage of a project's entities and writes it
into the project's reports/ folder as plain .txt files.

Deliberately does not touch the documents table or bypass triage.ingestion.loader --
every pipeline stage re-reads report text from disk via the file's path (see
pipeline/relevance.py, extraction.py, verification.py), so a search result has to
become a real file before it can be treated like an uploaded report. Once written,
these files are indistinguishable from uploaded reports: `triage ingest` picks them up
the same way.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from triage.config import EntityDef
from triage.ingestion.loader import MIN_USABLE_CHARS

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
DEFAULT_MAX_RESULTS = 20
REQUEST_TIMEOUT_SECONDS = 60
TIME_RANGE_PRESETS = {"day", "week", "month", "year", "all"}

_dotenv_loaded = False


class TavilySearchError(RuntimeError):
    """Raised when the Tavily API call itself fails (missing/bad key, network, non-2xx)."""


@dataclass
class SearchSummary:
    fetched: int
    written: int
    skipped_empty: int


def _get_api_key() -> str:
    global _dotenv_loaded
    if not _dotenv_loaded:
        load_dotenv()
        _dotenv_loaded = True
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        raise TavilySearchError(
            "TAVILY_API_KEY not set -- add it to your .env alongside ANTHROPIC_API_KEY."
        )
    return key


def resolve_date_params(
    *, time_range: str | None, start_date: str | None, end_date: str | None
) -> dict:
    """Validates the CLI/UI-level timeframe inputs and converts them into the Tavily
    payload fields that express them. Exactly one of `time_range` or the
    `(start_date, end_date)` pair must be given -- a search's timeframe is required,
    never silently defaulted (`time_range="all"` is the explicit no-filter choice)."""
    has_range = bool(start_date or end_date)
    if time_range and has_range:
        raise TavilySearchError(
            "Pass either --time-range or --start-date/--end-date, not both."
        )
    if not time_range and not has_range:
        raise TavilySearchError(
            "A search timeframe is required: pass --time-range "
            "(day/week/month/year/all) or --start-date/--end-date."
        )

    if time_range:
        if time_range not in TIME_RANGE_PRESETS:
            raise TavilySearchError(
                f"--time-range must be one of {sorted(TIME_RANGE_PRESETS)}, got {time_range!r}."
            )
        return {} if time_range == "all" else {"time_range": time_range}

    if not (start_date and end_date):
        raise TavilySearchError("Both --start-date and --end-date are required for a custom range.")
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError as exc:
        raise TavilySearchError(f"Dates must be YYYY-MM-DD: {exc}") from exc
    if start > end:
        raise TavilySearchError(f"--start-date {start_date} is after --end-date {end_date}.")
    return {"start_date": start_date, "end_date": end_date}


def _raw_search(query: str, max_results: int, date_params: dict) -> list[dict]:
    payload = {
        "api_key": _get_api_key(),
        "query": query,
        "topic": "news",
        "max_results": max_results,
        "include_raw_content": "text",
        **date_params,
    }
    req = urllib.request.Request(
        TAVILY_SEARCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise TavilySearchError(f"Tavily API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise TavilySearchError(f"Tavily API request failed: {exc.reason}") from exc
    return body.get("results", [])


def _report_filename(url: str) -> str:
    return f"tavily-{hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]}.txt"


def _report_text(result: dict) -> str:
    body = (result.get("raw_content") or result.get("content") or "").strip()
    header_lines = [
        f"Source: {result.get('url', '')}",
        f"Title: {result.get('title', '')}",
    ]
    if result.get("published_date"):
        header_lines.append(f"Published: {result['published_date']}")
    return "\n".join(header_lines) + "\n\n" + body


def parse_report_header(text: str, *, fallback_title: str = "") -> dict:
    """Inverse of _report_text: pulls the Source/Title/Published header back out of a
    report's saved text, for display in the UI. Falls back gracefully for files
    without that header (e.g. manually uploaded reports) -- the whole text becomes
    the body and fallback_title (typically the filename) is used as the title."""
    lines = text.split("\n")
    source = title = published = ""
    body_start = 0
    for i, line in enumerate(lines[:6]):
        if line.startswith("Source:"):
            source = line[len("Source:"):].strip()
        elif line.startswith("Title:"):
            title = line[len("Title:"):].strip()
        elif line.startswith("Published:"):
            published = line[len("Published:"):].strip()
        if line.strip() == "" and (source or title):
            body_start = i + 1
            break
    body = "\n".join(lines[body_start:]).strip() if (source or title) else text.strip()
    return {"title": title or fallback_title, "source": source, "published": published, "body": body}


def search_entity_into_reports(
    entity: EntityDef,
    reports_dir: Path,
    max_results: int = DEFAULT_MAX_RESULTS,
    date_params: dict | None = None,
) -> SearchSummary:
    reports_dir = Path(reports_dir)
    results = _raw_search(entity.name, max_results, date_params or {})

    written = 0
    skipped_empty = 0
    for result in results:
        url = result.get("url", "")
        text = _report_text(result)
        body_only = (result.get("raw_content") or result.get("content") or "").strip()
        if len(body_only) < MIN_USABLE_CHARS:
            skipped_empty += 1
            continue
        (reports_dir / _report_filename(url)).write_text(text, encoding="utf-8")
        written += 1

    return SearchSummary(fetched=len(results), written=written, skipped_empty=skipped_empty)
