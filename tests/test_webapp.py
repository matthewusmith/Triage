"""End-to-end test of the Flask web app against the fake Anthropic client and a
monkeypatched Tavily search -- proves search -> pipeline -> review -> export works
through the real HTTP surface, not just the underlying pipeline functions."""

import io
import time
import zipfile

import pytest

from tests.fake_anthropic import FakeClient
from triage.db.store import TriageStore
from triage.ingestion import tavily_search
from triage.llm.prompts import EXTRACTION_TOOL_NAME, RELEVANCE_TOOL_NAME, SUMMARY_TOOL_NAME, VERIFICATION_TOOL_NAME
from triage.schema import Datapoint, GroundingStatus, VerificationStatus
from triage.webapp import app as webapp_app
from triage.webapp import jobs
from triage.webapp.app import create_app

ARTICLE_BODY = (
    "Test Group secured a major new funding partnership with a foreign government this year, "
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
        # Not actually consumed: test_manual_upload_is_ingested's second (uploaded)
        # document doesn't mention "Test Group" anywhere in its text, so the
        # deterministic pre-filter scan fast-paths it (no LLM call) rather than using
        # this script entry -- left here as a harmless unused step.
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


def test_full_search_to_export_flow(client, tmp_path):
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
    assert card["description"] == "Evidence of funding."
    assert "funding partnership" in card["summary"]
    assert overview["run_count"] == 1
    assert overview["last_run"]["time_range"] == "month"
    assert overview["last_run"]["start_date"] is None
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
    assert findings_after[0]["review_source"] == "human"

    export_resp = client.get(f"/api/projects/{slug}/export")
    assert export_resp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(export_resp.data))
    assert set(zf.namelist()) == {"datapoints.csv", "relevance_summary.csv", "relevance_entities.csv"}
    assert b"Test Group" in zf.read("datapoints.csv")

    # Download-only: no persistent copy left in the project's exports/ folder.
    exports_dir = tmp_path / "web-projects" / slug / "exports"
    assert list(exports_dir.iterdir()) == []


def test_findings_response_includes_pagination_metadata(client):
    resp = _submit_search(client)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"])
    slug = data["project"]

    page = client.get(f"/api/projects/{slug}/findings?page=1&page_size=1").get_json()
    assert page["page"] == 1
    assert page["page_size"] == 1
    assert page["total"] == 1
    assert len(page["findings"]) == 1


def test_findings_can_be_scoped_to_one_document(client, tmp_path):
    # Seeds two different indicators' findings on the same report -- the report
    # reader's "other findings in this report" list depends on the findings endpoint
    # being able to return every finding for one document_id regardless of indicator.
    resp = _submit_search(client)
    slug = resp.get_json()["project"]
    _wait_for_job(client, resp.get_json()["job_id"])

    document_id = client.get(f"/api/projects/{slug}/findings").get_json()["findings"][0]["document_id"]

    with TriageStore(tmp_path / "web-projects" / slug / "triage.db") as store:
        store.insert_datapoints(
            document_id,
            [
                Datapoint(
                    entity_name="Test Group", indicator_name="financial_health",
                    assessment="Test Group secured a new funding partnership.",
                    evidence_quote="secured a major new funding partnership with a foreign government",
                    grounding_status=GroundingStatus.CONFIRMED, verification_status=VerificationStatus.SUPPORTED,
                ),
                Datapoint(
                    entity_name="Test Group", indicator_name="leadership",
                    assessment="A second, unrelated finding from the same report.",
                    evidence_quote="according to officials familiar with the matter",
                    grounding_status=GroundingStatus.CONFIRMED, verification_status=VerificationStatus.SUPPORTED,
                ),
            ],
            model_version="test", project_config_hash="test",
        )

    scoped = client.get(f"/api/projects/{slug}/findings?document_id={document_id}").get_json()["findings"]
    assert {f["indicator_slug"] for f in scoped} == {"financial_health", "leadership"}
    assert all(f["document_id"] == document_id for f in scoped)

    assert client.get(f"/api/projects/{slug}/findings?document_id=999999").get_json()["findings"] == []

    doc = client.get(f"/api/projects/{slug}/documents/{document_id}").get_json()
    assert doc["id"] == document_id


def test_bulk_review_updates_every_listed_finding(client):
    resp = _submit_search(client)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"])
    slug = data["project"]

    finding_id = client.get(f"/api/projects/{slug}/findings").get_json()["findings"][0]["id"]
    resp = client.post(
        f"/api/projects/{slug}/findings/bulk-review",
        json={"ids": [finding_id], "status": "dismissed", "note": "Bulk-dismissed."},
    )
    assert resp.status_code == 200
    assert resp.get_json()["count"] == 1

    findings = client.get(f"/api/projects/{slug}/findings").get_json()["findings"]
    assert findings[0]["review_status"] == "dismissed"
    assert findings[0]["review_source"] == "human"


def test_auto_triage_preview_apply_and_override(client):
    resp = _submit_search(client)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"])
    slug = data["project"]

    # The one finding is grounded exactly + verified supported + unreviewed --
    # eligible for auto-triage.
    preview = client.get(f"/api/projects/{slug}/findings/auto-triage").get_json()
    assert preview["count"] == 1

    apply_resp = client.post(f"/api/projects/{slug}/findings/auto-triage")
    assert apply_resp.status_code == 200
    assert apply_resp.get_json()["count"] == 1

    findings = client.get(f"/api/projects/{slug}/findings").get_json()["findings"]
    assert findings[0]["review_status"] == "confirmed"
    assert findings[0]["review_source"] == "auto_rule"

    # Nothing left to auto-triage now that the only finding is no longer unreviewed.
    assert client.get(f"/api/projects/{slug}/findings/auto-triage").get_json()["count"] == 0

    # An analyst opening and overriding it by hand always wins.
    finding_id = findings[0]["id"]
    client.post(f"/api/projects/{slug}/findings/{finding_id}/review", json={"status": "confirmed", "note": "Checked it myself."})
    findings_after = client.get(f"/api/projects/{slug}/findings").get_json()["findings"]
    assert findings_after[0]["review_source"] == "human"
    assert findings_after[0]["review_note"] == "Checked it myself."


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

    # A manual upload isn't a search -- it must not add a search_runs row.
    runs = client.get(f"/api/projects/{slug}/runs").get_json()["runs"]
    assert len(runs) == 1


def test_projects_list_and_run_history_after_a_search(client):
    resp = _submit_search(client)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"])
    slug = data["project"]

    projects = client.get("/api/projects").get_json()["projects"]
    assert len(projects) == 1
    entry = projects[0]
    assert entry["slug"] == slug
    assert entry["name"] == "Test Group"
    assert entry["run_count"] == 1
    assert entry["last_search_status"] == "done"
    assert entry["last_searched_at"] is not None
    assert entry["datapoints_total"] == 1
    assert entry["indicators"] == ["Financial health"]

    runs = client.get(f"/api/projects/{slug}/runs").get_json()["runs"]
    assert len(runs) == 1
    run = runs[0]
    assert run["time_range"] == "month"
    assert run["start_date"] is None
    assert run["indicator_names"] == ["Financial health"]
    assert run["status"] == "done"
    assert run["fetched_count"] == 1
    assert run["written_count"] == 1


def test_projects_list_is_empty_before_any_search(client):
    assert client.get("/api/projects").get_json()["projects"] == []


def test_chat_message_persists_and_replies(client, monkeypatch):
    resp = _submit_search(client)
    slug = resp.get_json()["project"]
    _wait_for_job(client, resp.get_json()["job_id"])

    chat_fake = FakeClient([{"text": "No, none of the reports mention Africa."}])
    monkeypatch.setattr(webapp_app, "get_client", lambda: chat_fake)

    resp = client.post(f"/api/projects/{slug}/chat", json={"message": "Anything about Africa?"})
    assert resp.status_code == 200
    reply = resp.get_json()["reply"]
    assert reply["role"] == "assistant"
    assert reply["content"] == "No, none of the reports mention Africa."

    history = client.get(f"/api/projects/{slug}/chat").get_json()["messages"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "Anything about Africa?"
    assert history[1]["content"] == "No, none of the reports mention Africa."

    # The document dump sent to the model actually carries the ingested report.
    sent_system = chat_fake.calls[0]["system"]
    assert any(ARTICLE_BODY in block["text"] for block in sent_system)

    # Both endpoints resolve the citation index the frontend turns into clickable
    # links -- title/outlet computed the same way Overview's "Reports returned" is.
    citations = client.get(f"/api/projects/{slug}/chat").get_json()["citations"]
    assert len(citations) == 1
    citation = next(iter(citations.values()))
    assert citation["title"] == "Example Coverage"
    assert citation["outlet"] == "example.com"
    assert isinstance(citation["id"], int)


def test_chat_requires_a_message(client):
    resp = _submit_search(client)
    slug = resp.get_json()["project"]
    _wait_for_job(client, resp.get_json()["job_id"])

    resp = client.post(f"/api/projects/{slug}/chat", json={"message": "   "})
    assert resp.status_code == 400


def test_chat_clear_empties_history(client, monkeypatch):
    resp = _submit_search(client)
    slug = resp.get_json()["project"]
    _wait_for_job(client, resp.get_json()["job_id"])

    monkeypatch.setattr(webapp_app, "get_client", lambda: FakeClient([{"text": "ack"}]))
    client.post(f"/api/projects/{slug}/chat", json={"message": "hello"})
    assert len(client.get(f"/api/projects/{slug}/chat").get_json()["messages"]) == 2

    resp = client.post(f"/api/projects/{slug}/chat/clear")
    assert resp.status_code == 200
    assert client.get(f"/api/projects/{slug}/chat").get_json()["messages"] == []


def test_chat_is_isolated_per_project(client, monkeypatch):
    resp_a = _submit_search(client, group="Group A")
    slug_a = resp_a.get_json()["project"]
    _wait_for_job(client, resp_a.get_json()["job_id"])

    # Group B's own background pipeline job is irrelevant here (and the shared fixture's
    # scripted pipeline steps are already spent on Group A) -- only its project
    # directory/config, written synchronously before the job starts, is needed for its
    # chat endpoint to resolve to a real (empty) database.
    resp_b = _submit_search(client, group="Group B")
    slug_b = resp_b.get_json()["project"]

    monkeypatch.setattr(webapp_app, "get_client", lambda: FakeClient([{"text": "reply for A"}]))
    client.post(f"/api/projects/{slug_a}/chat", json={"message": "question for A"})

    assert len(client.get(f"/api/projects/{slug_a}/chat").get_json()["messages"]) == 2
    assert client.get(f"/api/projects/{slug_b}/chat").get_json()["messages"] == []
