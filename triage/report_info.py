"""Title / outlet / publish date for a saved report, read from the header the search step
writes into its file (see parse_report_header). Shared by the web app's views and the
report-writing pass, which both need to name a finding's source."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from triage.ingestion.tavily_search import parse_report_header


def outlet_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def report_info(filepath: str, filename: str) -> dict:
    """A report whose file has gone missing or unreadable falls back to its filename
    rather than failing the whole response -- callers feed tables that must keep working."""
    try:
        header = parse_report_header(Path(filepath).read_text(encoding="utf-8"), fallback_title=filename)
    except OSError:
        return {"title": filename, "outlet": "", "published": ""}
    return {
        "title": header["title"],
        "outlet": outlet_from_url(header["source"]),
        "published": header["published"],
    }
