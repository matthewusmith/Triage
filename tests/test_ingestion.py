from pathlib import Path

from triage.ingestion.loader import load_one, load_reports

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "sample_project" / "reports"


def test_loads_txt_report():
    doc = load_one(FIXTURE_DIR / "relevant_doc.txt")
    assert doc.ingestion_status == "ok"
    assert "Group Alpha" in doc.text
    assert doc.char_count == len(doc.text)
    assert doc.filename == "relevant_doc.txt"


def test_file_hash_is_stable():
    a = load_one(FIXTURE_DIR / "relevant_doc.txt")
    b = load_one(FIXTURE_DIR / "relevant_doc.txt")
    assert a.file_hash == b.file_hash
    c = load_one(FIXTURE_DIR / "irrelevant_doc.txt")
    assert a.file_hash != c.file_hash


def test_empty_text_below_minimum_length(tmp_path):
    tiny = tmp_path / "tiny.txt"
    tiny.write_text("hi", encoding="utf-8")
    doc = load_one(tiny)
    assert doc.ingestion_status == "empty_text"


def test_unsupported_format_marks_error(tmp_path):
    bad = tmp_path / "notes.docx"
    bad.write_bytes(b"not a real docx")
    doc = load_one(bad)
    assert doc.ingestion_status == "error"
    assert "unsupported" in doc.error_message.lower()


def test_load_reports_finds_all_supported_files():
    docs = load_reports(FIXTURE_DIR)
    filenames = {d.filename for d in docs}
    assert "relevant_doc.txt" in filenames
    assert "irrelevant_doc.txt" in filenames
    assert "mixed_findings_doc.txt" in filenames
