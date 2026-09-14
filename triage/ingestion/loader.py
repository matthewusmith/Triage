"""Load reports from a project's reports/ folder into plain text + metadata.

Ported pattern from STIX_Generator's ingestion/loader.py (PDF via pypdf, txt/md read
directly, whole document as one string -- no chunking, since these are short 2-3 page
documents that fit in a single LLM call).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md"}

# A "successfully parsed" PDF with no real text layer (e.g. a scanned image) still
# returns a string -- usually empty or near-empty. Below this length, treat it as
# unusable input rather than silently triaging near-nothing as "not relevant".
MIN_USABLE_CHARS = 40


@dataclass
class Document:
    filename: str
    filepath: Path
    title: str | None
    text: str
    char_count: int
    file_hash: str
    ingestion_status: str  # "ok" | "empty_text" | "error"
    error_message: str = ""


def load_pdf(path: Path) -> str:
    reader = PdfReader(str(path))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n\n".join(pages).strip()


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_one(path: Path) -> Document:
    path = Path(path)
    suffix = path.suffix.lower()
    file_hash = _file_hash(path)

    try:
        if suffix == ".pdf":
            text = load_pdf(path)
        elif suffix in (".txt", ".md"):
            text = load_text(path)
        else:
            raise ValueError(f"unsupported report format: {suffix}")
    except Exception as exc:  # noqa: BLE001 -- surfaced via ingestion_status, not raised
        return Document(
            filename=path.name,
            filepath=path,
            title=None,
            text="",
            char_count=0,
            file_hash=file_hash,
            ingestion_status="error",
            error_message=str(exc),
        )

    status = "ok" if len(text) >= MIN_USABLE_CHARS else "empty_text"
    return Document(
        filename=path.name,
        filepath=path,
        title=None,
        text=text,
        char_count=len(text),
        file_hash=file_hash,
        ingestion_status=status,
    )


def load_reports(reports_dir: Path) -> list[Document]:
    # Resolved to an absolute path so the Document.filepath stored in the DB stays
    # readable later regardless of what process/cwd re-reads it (e.g. a long-running
    # web server request handled well after ingestion, possibly launched from a
    # different working directory than whatever relative path was passed in here).
    reports_dir = Path(reports_dir).resolve()
    paths = sorted(
        p for p in reports_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
    )
    return [load_one(p) for p in paths]
