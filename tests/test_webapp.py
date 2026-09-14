"""End-to-end test of the Flask web app against the fake Anthropic client and a
monkeypatched Tavily search -- proves search -> pipeline -> review -> export works
through the real HTTP surface, not just the underlying pipeline functions."""

import io
import time
import zipfile

import pytest

from tests.fake_anthropic import FakeClient
from triage.ingestion import tavily_search
from triage.llm.prompts import EXTRACTION_TOOL_NAME, RELEVANCE_TOOL_NAME, SUMMARY_TOOL_NAME, VERIFICATION_TOOL_NAME
from triage.webapp import jobs
from triage.webapp.app import create_app

ARTICLE_BODY = (
    "The group secured a major new funding partnership with a foreign government this year, "
    "according to officials familiar with the matter."
)


def _fake_tavily_result():
    return {
        "url": "https://example.com/article",
        "title": "Example Coverage",
        "raw_content": ARTICLE_BODY,
        "published_date": "Mon, 01 Sep 2026 00:00:00 GMT",
    }


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        tavily_search, "_raw_search", lambda query, max_results, date_params: [_fake_tavily_result()]
    )
    fake = FakeClient([
        {
            "tool": RELEVANCE_TOOL_NAME,
            "input": {
                "document_relevant": True,
                "entities": [{"entity_name": "Test Group", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "funding discussed"}],
            },
        },
        {
            "tool": EXTRACTION_TOOL_NAME,
            "input": {
                "datapoints": [
                    {
                        "entity_name": "Test Group", "indicator_name": "financial_health",
                        "assessment": "Test Group secured a new funding partnership with a foreign government.",
                        "evidence_quote": "secured a major new funding partnership with a foreign government",
                    }
                ]
            },
        },
        {
            "tool": VERIFICATION_TOOL_NAME,
            "input": {"verdicts": [{"index": 0, "verdict": "supported", "note": ""}]},
        },
        {
            "tool": SUMMARY_TOOL_NAME,
            "input": {"summary": "Test Group secured a new funding partnership with a foreign government."},
        },
        # Consumed only by test_manual_upload_is_ingested's second (uploaded) document --
        # not relevant, so no further extraction/verification/summarization calls follow.
        {
            "tool": RELEVANCE_TOOL_NAME,
            "input": {"document_relevant": False, "entities": [{"entity_name": "Test Group", "mentioned": False, "indicators_touched": [], "reason": "not mentioned"}]},
        },
    ])
    monkeypatch.setattr(jobs, "get_client", lambda: fake)

    app = create_app(tmp_path / "web-projects")
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def _wait_for_job(client, job_id, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = client.get(f"/api/jobs/{job_id}")
        job = resp.get_json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish in time")


def _submit_search(client, **overrides):
    body = {
        "group": "Test Group",
        "aliases": [],
        "indicators": [{"name": "Financial health", "description": "Evidence of funding."}],
        "timeframe": {"time_range": "month"},
    }
    body.update(overrides)
    return client.post("/api/search", json=body)


def test_search_requires_group_and_indicators(client):
    resp = client.post("/api/search", json={"group": "", "indicators": [], "timeframe": {"time_range": "month"}})
    assert resp.status_code == 400

    resp = client.post("/api/search", json={"group": "Test Group", "indicators": [], "timeframe": {"time_range": "month"}})
    assert resp.status_code == 400


def test_search_requires_a_timeframe(client):
    resp = _submit_search(client, timeframe={})
    assert resp.status_code == 400


def test_full_search_to_export_flow(client):
    resp = _submit_search(client)
    assert resp.status_code == 200
    data = resp.get_json()
    job = _wait_for_job(client, data["job_id"])
    assert job["status"] == "done", job

    slug = data["project"]

    overview = client.get(f"/api/projects/{slug}/overview").get_json()
    assert overview["group"] == "Test Group"
    assert overview["stats"]["datapoints_total"] == 1
    card = next(c for c in overview["indicators"] if c["slug"] == "financial_health")
    assert card["name"] == "Financial health"
    assert "funding partnership" in card["summary"]
    assert len(overview["sources"]) == 1
    assert overview["sources"][0]["outlet"] == "example.com"

    findings = client.get(f"/api/projects/{slug}/findings").get_json()["findings"]
    assert len(findings) == 1
    finding = findings[0]
    assert finding["verification_status"] == "supported"
    assert finding["grounding_status"] == "confirmed"
    assert finding["review_status"] == "unreviewed"

    doc = client.get(f"/api/projects/{slug}/documents/{finding['document_id']}").get_json()
    assert doc["title"] == "Example Coverage"
    assert doc["outlet"] == "example.com"
    assert finding["evidence_quote"] in doc["body"]

    review_resp = client.post(
        f"/api/projects/{slug}/findings/{finding['id']}/review",
        json={"status": "confirmed", "note": "Looks right."},
    )
    assert review_resp.status_code == 200

    findings_after = client.get(f"/api/projects/{slug}/findings").get_json()["findings"]
    assert findings_after[0]["review_status"] == "confirmed"
    assert findings_after[0]["review_note"] == "Looks right."

    export_resp = client.get(f"/api/projects/{slug}/export")
    assert export_resp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(export_resp.data))
    assert set(zf.namelist()) == {"datapoints.csv", "relevance_summary.csv", "relevance_entities.csv"}
    assert b"Test Group" in zf.read("datapoints.csv")


def test_unknown_project_is_404(client):
    resp = client.get("/api/projects/does-not-exist/overview")
    assert resp.status_code == 404


def test_manual_upload_is_ingested(client, tmp_path):
    resp = _submit_search(client)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"])
    slug = data["project"]

    upload_resp = client.post(
        f"/api/projects/{slug}/reports",
        data={"files": (io.BytesIO(b"Some manually uploaded report text, long enough to count as usable."), "manual.txt")},
        content_type="multipart/form-data",
    )
    assert upload_resp.status_code == 200
    job = _wait_for_job(client, upload_resp.get_json()["job_id"])
    assert job["status"] == "done", job

    overview = client.get(f"/api/projects/{slug}/overview").get_json()
    assert overview["stats"]["documents_total"] == 2
