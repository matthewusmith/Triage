import pytest

from triage.config import EntityDef
from triage.ingestion import tavily_search
from triage.ingestion.tavily_search import (
    TavilySearchError,
    resolve_date_params,
    search_entity_into_reports,
)


def _fake_result(url="https://example.com/a", title="A report", raw_content="x" * 100):
    return {"url": url, "title": title, "raw_content": raw_content, "published_date": "2026-01-01"}


def test_writes_one_file_per_result(tmp_path, monkeypatch):
    monkeypatch.setattr(
        tavily_search, "_raw_search", lambda query, max_results, date_params: [_fake_result()]
    )
    summary = search_entity_into_reports(EntityDef(name="Sinaloa Cartel"), tmp_path)
    assert summary.fetched == 1
    assert summary.written == 1
    files = list(tmp_path.glob("tavily-*.txt"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "Source: https://example.com/a" in text
    assert "Title: A report" in text


def test_skips_results_below_minimum_length(tmp_path, monkeypatch):
    monkeypatch.setattr(
        tavily_search, "_raw_search", lambda query, max_results, date_params: [_fake_result(raw_content="hi")]
    )
    summary = search_entity_into_reports(EntityDef(name="Sinaloa Cartel"), tmp_path)
    assert summary.written == 0
    assert summary.skipped_empty == 1
    assert list(tmp_path.glob("tavily-*.txt")) == []


def test_same_url_rewrites_same_filename(tmp_path, monkeypatch):
    monkeypatch.setattr(
        tavily_search, "_raw_search", lambda query, max_results, date_params: [_fake_result()]
    )
    search_entity_into_reports(EntityDef(name="Sinaloa Cartel"), tmp_path)
    search_entity_into_reports(EntityDef(name="Sinaloa Cartel"), tmp_path)
    assert len(list(tmp_path.glob("tavily-*.txt"))) == 1


def test_missing_api_key_raises(tmp_path, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(tavily_search, "load_dotenv", lambda: None)
    monkeypatch.setattr(tavily_search, "_dotenv_loaded", True)
    with pytest.raises(TavilySearchError):
        search_entity_into_reports(EntityDef(name="Sinaloa Cartel"), tmp_path)


def test_resolve_date_params_all_time_means_no_filter():
    assert resolve_date_params(time_range="all", start_date=None, end_date=None) == {}


def test_resolve_date_params_preset():
    assert resolve_date_params(time_range="week", start_date=None, end_date=None) == {"time_range": "week"}


def test_resolve_date_params_custom_range():
    result = resolve_date_params(time_range=None, start_date="2026-08-01", end_date="2026-09-01")
    assert result == {"start_date": "2026-08-01", "end_date": "2026-09-01"}


def test_resolve_date_params_requires_a_timeframe():
    with pytest.raises(TavilySearchError):
        resolve_date_params(time_range=None, start_date=None, end_date=None)


def test_resolve_date_params_rejects_both_preset_and_range():
    with pytest.raises(TavilySearchError):
        resolve_date_params(time_range="week", start_date="2026-08-01", end_date="2026-09-01")


def test_resolve_date_params_rejects_partial_range():
    with pytest.raises(TavilySearchError):
        resolve_date_params(time_range=None, start_date="2026-08-01", end_date=None)


def test_resolve_date_params_rejects_bad_date_format():
    with pytest.raises(TavilySearchError):
        resolve_date_params(time_range=None, start_date="08/01/2026", end_date="2026-09-01")


def test_resolve_date_params_rejects_start_after_end():
    with pytest.raises(TavilySearchError):
        resolve_date_params(time_range=None, start_date="2026-09-01", end_date="2026-08-01")
