"""End-to-end test of the Flask web app against the fake Anthropic client and a
monkeypatched Tavily search -- proves search -> pipeline -> review -> export works
through the real HTTP surface, not just the underlying pipeline functions."""

import io
import threading
import time
import zipfile
from types import SimpleNamespace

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


def _wait_for_job(client, job_id, timeout=5.0, statuses=("done", "error")):
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = client.get(f"/api/jobs/{job_id}")
        job = resp.get_json()
        if job["status"] in statuses:
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish in time")


def _submit_search(client, **overrides):
    body = {
        "group": "Test Group",
        "aliases": [],
        "indicators": [{"name": "Financial health", "description": "Evidence of funding."}],
        "timeframe": {"time_range": "month"},
        # Most existing tests want the pipeline to run straight through, same as before
        # this option existed -- tests of the review gate itself override it back on.
        "review_before_continue": False,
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
    assert card["grounded"] == 1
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


# --- Review gate: pausing after relevance, before extraction, for the analyst's OK -----------

def test_review_before_continue_pauses_after_relevance_before_extraction(client):
    resp = _submit_search(client, review_before_continue=True)
    data = resp.get_json()
    job = _wait_for_job(client, data["job_id"], statuses=("awaiting_review", "done", "error"))
    assert job["status"] == "awaiting_review", job

    slug = data["project"]
    # Relevance ran (the report already has a verdict, below) but extraction hasn't --
    # no findings exist yet, which is exactly the point: nothing costlier than the
    # relevance call has run without the analyst signing off first.
    assert client.get(f"/api/projects/{slug}/findings").get_json()["findings"] == []
    screening = client.get(f"/api/projects/{slug}/screening").get_json()
    assert screening["funnel"]["total"] == 1
    assert screening["funnel"]["no_findings"] == 1  # judged relevant, not yet extracted


def test_review_before_continue_defaults_true_when_omitted(client):
    resp = client.post("/api/search", json={
        "group": "Test Group", "aliases": [],
        "indicators": [{"name": "Financial health", "description": "Evidence of funding."}],
        "timeframe": {"time_range": "month"},
    })
    data = resp.get_json()
    job = _wait_for_job(client, data["job_id"], statuses=("awaiting_review", "done", "error"))
    assert job["status"] == "awaiting_review", job


def test_continue_resumes_extraction_verification_and_summarization(client):
    resp = _submit_search(client, review_before_continue=True)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"], statuses=("awaiting_review",))
    slug = data["project"]

    continue_resp = client.post(f"/api/projects/{slug}/continue")
    assert continue_resp.status_code == 200
    job = _wait_for_job(client, continue_resp.get_json()["job_id"])
    assert job["status"] == "done", job

    findings = client.get(f"/api/projects/{slug}/findings").get_json()["findings"]
    assert len(findings) == 1
    assert findings[0]["verification_status"] == "supported"
    overview = client.get(f"/api/projects/{slug}/overview").get_json()
    assert "funding partnership" in overview["indicators"][0]["summary"]


def test_continue_is_refused_while_another_run_is_in_progress(client, monkeypatch):
    resp = _submit_search(client, review_before_continue=True)
    data = resp.get_json()
    _wait_for_job(client, data["job_id"], statuses=("awaiting_review",))
    slug = data["project"]

    monkeypatch.setattr(jobs, "active_job_id", lambda project_dir: "busy-job")
    resp = client.post(f"/api/projects/{slug}/continue")
    assert resp.status_code == 409 and resp.get_json()["job_id"] == "busy-job"


def test_screening_recheck_is_allowed_while_awaiting_review(client, tmp_path):
    # Pausing after relevance frees the project's job slot right away -- the analyst
    # should be able to act on a screening row (ask the model / include) without
    # "already running", the same way they could later from the "Not used" list.
    # (Report A is still pending extraction at this point too, since it was never
    # reached before the pause -- what the recheck's background job then does with
    # that is exercised elsewhere; this test only cares that it isn't refused.)
    slug, ids = _seed_screening(client, tmp_path, review_before_continue=True)

    resp = client.post(
        f"/api/projects/{slug}/screening/recheck", json={"action": "ask_model", "document_ids": [ids["c"]]}
    )
    assert resp.status_code == 200  # not refused as "already running" while paused
    _wait_for_job(client, resp.get_json()["job_id"], statuses=("done", "error"))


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


def test_overview_card_reports_grounding_breakdown(client, tmp_path):
    """grounded on an Overview indicator card is confirmed+fuzzy_match, independent of
    verification_status or review state -- a pipeline-side signal (see DESIGN.md's Two
    Ledgers Rule), available even before anything's been reviewed."""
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
                    assessment="Confirmed finding.", evidence_quote="secured a major new funding partnership",
                    grounding_status=GroundingStatus.CONFIRMED, verification_status=VerificationStatus.SUPPORTED,
                ),
                Datapoint(
                    entity_name="Test Group", indicator_name="financial_health",
                    assessment="Fuzzy-matched finding.", evidence_quote="secured a new funding partnership",
                    grounding_status=GroundingStatus.FUZZY_MATCH, verification_status=VerificationStatus.SUPPORTED,
                ),
                Datapoint(
                    entity_name="Test Group", indicator_name="financial_health",
                    assessment="Hallucinated finding.", evidence_quote="something never said in this article",
                    grounding_status=GroundingStatus.NOT_FOUND, verification_status=VerificationStatus.PENDING,
                ),
            ],
            model_version="test", project_config_hash="test",
        )

    card = next(
        c for c in client.get(f"/api/projects/{slug}/overview").get_json()["indicators"]
        if c["slug"] == "financial_health"
    )
    assert card["count"] == 3
    assert card["grounded"] == 2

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


# --- job failure reporting and the per-project run guard ---------------------------------


def _good_pipeline_script():
    return [
        {"tool": RELEVANCE_TOOL_NAME, "input": {
            "document_relevant": True,
            "entities": [{"entity_name": "Test Group", "mentioned": True, "indicators_touched": ["financial_health"], "reason": "funding discussed"}],
        }},
        {"tool": EXTRACTION_TOOL_NAME, "input": {"datapoints": [{
            "entity_name": "Test Group", "indicator_name": "financial_health",
            "assessment": "Test Group secured a new funding partnership with a foreign government.",
            "evidence_quote": "secured a major new funding partnership with a foreign government",
        }]}},
        {"tool": VERIFICATION_TOOL_NAME, "input": {"verdicts": [{"index": 0, "verdict": "supported", "note": ""}]}},
        {"tool": SUMMARY_TOOL_NAME, "input": {"summary": "Test Group secured a new funding partnership."}},
    ]


def _invalid_relevance_script():
    # request_with_retries gives up after 1 + 3 schema-validation retries, raising
    # LLMCallFailure -- which the pass swallows per document, reporting it only via its
    # RunSummary. (An empty input fails RelevanceResult's required fields.)
    return [{"tool": RELEVANCE_TOOL_NAME, "input": {}} for _ in range(4)]


def test_run_that_fails_a_document_is_not_reported_as_a_clean_done(client, monkeypatch):
    monkeypatch.setattr(jobs, "get_client", lambda: FakeClient(_invalid_relevance_script()))

    data = _submit_search(client).get_json()
    job = _wait_for_job(client, data["job_id"])

    assert job["status"] == "done", job
    assert job["message"] != "Done."
    assert "1 item" in job["message"]
    assert len(job["failures"]) == 1
    assert job["failures"][0]["stage"] == "relevance"
    assert "example.com" in job["failures"][0]["error"] or "relevance:" in job["failures"][0]["error"]


def test_clean_run_reports_no_failures(client):
    data = _submit_search(client).get_json()
    job = _wait_for_job(client, data["job_id"])

    assert job["status"] == "done", job
    assert job["failures"] == []
    assert job["message"] == "Done."


def test_rerunning_a_project_retries_documents_that_failed(client, monkeypatch):
    # The failure banner tells the analyst that searching again retries what failed --
    # this pins that a failed document is left unprocessed (not recorded as a verdict).
    monkeypatch.setattr(jobs, "get_client", lambda: FakeClient(_invalid_relevance_script()))
    first = _submit_search(client).get_json()
    assert _wait_for_job(client, first["job_id"])["failures"]

    monkeypatch.setattr(jobs, "get_client", lambda: FakeClient(_good_pipeline_script()))
    second = _submit_search(client).get_json()
    job = _wait_for_job(client, second["job_id"])

    assert job["status"] == "done" and job["failures"] == [], job
    overview = client.get(f"/api/projects/{first['project']}/overview").get_json()
    assert overview["stats"]["datapoints_total"] == 1


def test_second_run_on_a_busy_project_is_refused_until_the_first_finishes(client, monkeypatch, tmp_path):
    started, release = threading.Event(), threading.Event()

    def blocking_create(**kwargs):
        started.set()
        release.wait(timeout=10)
        raise RuntimeError("released")

    blocker = SimpleNamespace(messages=SimpleNamespace(create=blocking_create))
    monkeypatch.setattr(jobs, "get_client", lambda: blocker)

    first = _submit_search(client)
    assert first.status_code == 200
    first_data = first.get_json()
    assert started.wait(timeout=5), "first job never reached its LLM call"

    try:
        # A repeat search is refused -- and must not rewrite project.yaml under the run.
        config_path = tmp_path / "web-projects" / first_data["project"] / "project.yaml"
        config_before = config_path.read_text(encoding="utf-8")
        again = _submit_search(client, indicators=[{"name": "Leadership", "description": "Changed."}])
        assert again.status_code == 409
        assert again.get_json()["job_id"] == first_data["job_id"]
        assert config_path.read_text(encoding="utf-8") == config_before

        # So is an upload -- and the file must not be written to the project.
        upload = client.post(
            f"/api/projects/{first_data['project']}/reports",
            data={"files": (io.BytesIO(b"Late upload text, long enough to count as usable."), "late.txt")},
            content_type="multipart/form-data",
        )
        assert upload.status_code == 409
        assert not (config_path.parent / "reports" / "late.txt").exists()
    finally:
        release.set()

    # The blocked run ends in an error (the fake raises a non-LLM exception)...
    assert _wait_for_job(client, first_data["job_id"])["status"] == "error"

    # ...and an errored run must free the project, not lock it out for good.
    monkeypatch.setattr(jobs, "get_client", lambda: FakeClient(_good_pipeline_script()))
    retry = _submit_search(client)
    assert retry.status_code == 200
    assert _wait_for_job(client, retry.get_json()["job_id"])["status"] == "done"


def test_finished_jobs_are_pruned_after_their_ttl(tmp_path):
    old_dir, new_dir = tmp_path / "old", tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()

    old_id = jobs._new_job(old_dir)
    jobs._finish(old_dir, old_id)
    jobs._set(old_id, finished_at=time.time() - jobs._FINISHED_JOB_TTL_SECONDS - 1)
    assert jobs.get_job(old_id) is not None  # still readable until the next job is created

    new_id = jobs._new_job(new_dir)
    try:
        assert jobs.get_job(old_id) is None
        assert jobs.get_job(new_id) is not None
    finally:
        jobs._finish(new_dir, new_id)


def test_two_different_projects_can_run_jobs_concurrently(client, monkeypatch, tmp_path):
    """The web app's per-project status display (state.jobsBySlug) depends on the
    backend actually allowing two different projects' jobs to run at the same time --
    jobs.active_job_id only refuses a second run for the SAME project (see
    test_second_run_on_a_busy_project_is_refused_until_the_first_finishes). This proves
    that server-side contract directly: both run genuinely concurrently, and each
    project dir's active_job_id reflects only its own job throughout."""
    started_a, release_a = threading.Event(), threading.Event()
    started_b, release_b = threading.Event(), threading.Event()

    def blocking_create_a(**kwargs):
        started_a.set()
        release_a.wait(timeout=10)
        raise RuntimeError("released a")

    def blocking_create_b(**kwargs):
        started_b.set()
        release_b.wait(timeout=10)
        raise RuntimeError("released b")

    blocker_a = SimpleNamespace(messages=SimpleNamespace(create=blocking_create_a))
    blocker_b = SimpleNamespace(messages=SimpleNamespace(create=blocking_create_b))
    # Which project's background thread calls get_client() first isn't deterministic,
    # so which blocker lands on which project doesn't matter -- only that both threads
    # end up blocked on their own event before either is released.
    clients = [blocker_a, blocker_b]
    monkeypatch.setattr(jobs, "get_client", lambda: clients.pop(0))

    first = _submit_search(client, group="Concurrent Group A")
    assert first.status_code == 200
    first_data = first.get_json()
    assert started_a.wait(timeout=5), "first project's job never reached its LLM call"

    second = _submit_search(client, group="Concurrent Group B")
    assert second.status_code == 200
    second_data = second.get_json()
    assert started_b.wait(timeout=5), "second project's job never reached its LLM call"

    assert first_data["job_id"] != second_data["job_id"]
    assert first_data["project"] != second_data["project"]

    dir_a = tmp_path / "web-projects" / first_data["project"]
    dir_b = tmp_path / "web-projects" / second_data["project"]
    # Both genuinely running at once -- neither refused the other -- and each project
    # dir reflects only its own job, never the other's.
    assert jobs.active_job_id(dir_a) == first_data["job_id"]
    assert jobs.active_job_id(dir_b) == second_data["job_id"]

    release_a.set()
    release_b.set()
    job_a = _wait_for_job(client, first_data["job_id"])
    job_b = _wait_for_job(client, second_data["job_id"])
    assert job_a["status"] == "error"
    assert job_b["status"] == "error"
    assert jobs.active_job_id(dir_a) is None
    assert jobs.active_job_id(dir_b) is None


def test_projects_list_reports_running_state_while_a_job_is_in_flight(client, monkeypatch):
    """/api/projects' running/running_job_id fields are what lets the sidebar show a
    sign of life for an entity the analyst isn't currently viewing (see
    attachToExternalJob in app.js) -- and flip back once the job ends."""
    started, release = threading.Event(), threading.Event()

    def blocking_create(**kwargs):
        started.set()
        release.wait(timeout=10)
        raise RuntimeError("released")

    blocker = SimpleNamespace(messages=SimpleNamespace(create=blocking_create))
    monkeypatch.setattr(jobs, "get_client", lambda: blocker)

    resp = _submit_search(client)
    data = resp.get_json()
    assert started.wait(timeout=5), "job never reached its LLM call"

    try:
        projects = client.get("/api/projects").get_json()["projects"]
        entry = next(p for p in projects if p["slug"] == data["project"])
        assert entry["running"] is True
        assert entry["running_job_id"] == data["job_id"]
    finally:
        release.set()

    _wait_for_job(client, data["job_id"])
    projects = client.get("/api/projects").get_json()["projects"]
    entry = next(p for p in projects if p["slug"] == data["project"])
    assert entry["running"] is False
    assert entry["running_job_id"] is None


# --- review by report: queue endpoint, per-report info, Overview progress ---------------------


def _seed_two_reports(client, tmp_path):
    """Runs the fake search (report A: 'Example Coverage', 1 finding), then adds a second
    report B with findings under two indicators, one of them flagged. Returns
    (slug, doc_a, doc_b, a_ids, b_ids)."""
    from triage.ingestion.loader import load_reports

    resp = _submit_search(client)
    slug = resp.get_json()["project"]
    _wait_for_job(client, resp.get_json()["job_id"])
    project = tmp_path / "web-projects" / slug

    (project / "reports" / "second.txt").write_text(
        "Source: https://other.example/story\nTitle: Second Coverage\nPublished: Tue, 02 Sep 2026\n\n"
        "Test Group replaced its treasurer. Analysts remain unsure who now controls the accounts.",
        encoding="utf-8",
    )
    with TriageStore(project / "triage.db") as store:
        for doc in load_reports(project / "reports"):
            store.insert_document(doc)
        rows = store.datapoints_with_review()
        a_ids = [r["id"] for r in rows]
        doc_a = rows[0]["document_id"]
        doc_b = next(d["id"] for d in store.all_documents() if d["filename"] == "second.txt")
        b_ids = store.insert_datapoints(
            doc_b,
            [
                Datapoint(entity_name="Test Group", indicator_name="leadership",
                          assessment="The treasurer was replaced.", evidence_quote="replaced its treasurer",
                          grounding_status=GroundingStatus.CONFIRMED),
                Datapoint(entity_name="Test Group", indicator_name="financial_health",
                          assessment="Control of the accounts is unclear.", evidence_quote="unsure who now controls",
                          grounding_status=GroundingStatus.CONFIRMED),
            ],
            model_version="test", project_config_hash="test",
        )
        store.update_verification(b_ids[0], VerificationStatus.SUPPORTED, "")
        store.update_verification(b_ids[1], VerificationStatus.OVERSTATED, "hedged in the source")
    return slug, doc_a, doc_b, a_ids, b_ids


def test_findings_response_describes_each_report_on_the_page(client, tmp_path):
    slug, doc_a, doc_b, a_ids, b_ids = _seed_two_reports(client, tmp_path)

    res = client.get(f"/api/projects/{slug}/findings?sort=by_report").get_json()
    reports = res["reports"]

    assert set(reports) == {str(doc_a), str(doc_b)}
    assert reports[str(doc_a)]["title"] == "Example Coverage"
    assert reports[str(doc_b)]["title"] == "Second Coverage"
    assert reports[str(doc_b)]["outlet"] == "other.example"
    b = reports[str(doc_b)]
    assert (b["total"], b["reviewed"], b["flagged_unreviewed"]) == (2, 0, 1)
    assert b["published"] == "Tue, 02 Sep 2026"

    # By report, B (it has an unreviewed flagged finding) leads, and stays contiguous.
    assert [f["document_id"] for f in res["findings"]] == [doc_b, doc_b, doc_a]


def test_report_progress_ignores_the_active_filter(client, tmp_path):
    slug, _doc_a, doc_b, _a, _b = _seed_two_reports(client, tmp_path)

    res = client.get(f"/api/projects/{slug}/findings?indicator=leadership&sort=by_report").get_json()

    assert [f["indicator_slug"] for f in res["findings"]] == ["leadership"]
    assert res["reports"][str(doc_b)]["total"] == 2  # both of B's findings, not just the visible one


def test_queue_is_the_whole_filtered_set_in_table_order_and_ignores_paging(client, tmp_path):
    slug, doc_a, doc_b, a_ids, b_ids = _seed_two_reports(client, tmp_path)

    queue = client.get(f"/api/projects/{slug}/findings/queue?sort=by_report").get_json()["queue"]
    assert [q["document_id"] for q in queue] == [doc_b, doc_b, doc_a]

    # Same order as the table, but not limited to its page size.
    page = client.get(f"/api/projects/{slug}/findings?sort=by_report&page_size=1").get_json()
    assert len(page["findings"]) == 1 and len(queue) == 3
    assert page["findings"][0]["id"] == queue[0]["id"]

    only_leadership = client.get(f"/api/projects/{slug}/findings/queue?indicator=leadership&sort=by_report").get_json()["queue"]
    assert [q["id"] for q in only_leadership] == [b_ids[0]]

    only_b = client.get(f"/api/projects/{slug}/findings/queue?document_id={doc_b}").get_json()["queue"]
    assert {q["id"] for q in only_b} == set(b_ids)


def test_queue_review_filter_drops_decided_findings(client, tmp_path):
    slug, _doc_a, _doc_b, _a, b_ids = _seed_two_reports(client, tmp_path)
    client.post(f"/api/projects/{slug}/findings/{b_ids[0]}/review", json={"status": "confirmed", "note": ""})

    queue = client.get(f"/api/projects/{slug}/findings/queue?review=unreviewed&sort=by_report").get_json()["queue"]

    assert b_ids[0] not in [q["id"] for q in queue]
    assert len(queue) == 2


def test_overview_lists_reports_in_review_order_with_progress(client, tmp_path):
    slug, doc_a, doc_b, a_ids, b_ids = _seed_two_reports(client, tmp_path)

    sources = client.get(f"/api/projects/{slug}/overview").get_json()["sources"]
    assert [s["document_id"] for s in sources] == [doc_b, doc_a]  # flagged-unreviewed first
    assert sources[0]["title"] == "Second Coverage"
    assert (sources[0]["count"], sources[0]["reviewed"], sources[0]["flagged_unreviewed"]) == (2, 0, 1)
    assert (sources[1]["count"], sources[1]["reviewed"], sources[1]["flagged_unreviewed"]) == (1, 0, 0)

    # Decide the flagged one and everything in A: A (finished) sinks below B (work left).
    client.post(f"/api/projects/{slug}/findings/{b_ids[1]}/review", json={"status": "dismissed", "note": ""})
    for finding_id in a_ids:
        client.post(f"/api/projects/{slug}/findings/{finding_id}/review", json={"status": "confirmed", "note": ""})

    sources = client.get(f"/api/projects/{slug}/overview").get_json()["sources"]
    assert [s["document_id"] for s in sources] == [doc_b, doc_a]
    assert (sources[0]["reviewed"], sources[0]["flagged_unreviewed"]) == (1, 0)
    assert sources[1]["reviewed"] == sources[1]["count"]


def test_a_missing_report_file_does_not_break_the_findings_page(client, tmp_path):
    slug, _doc_a, doc_b, _a, _b = _seed_two_reports(client, tmp_path)
    (tmp_path / "web-projects" / slug / "reports" / "second.txt").unlink()

    resp = client.get(f"/api/projects/{slug}/findings?sort=by_report")

    assert resp.status_code == 200
    assert resp.get_json()["reports"][str(doc_b)]["title"] == "second.txt"


# --- Screening data ("Not used" list, review gate): every retrieved report, why it was or wasn't used, and re-checking

NOT_RELEVANT_TEXT = "Source: https://blog.example/x\nTitle: Passing Mention\n\nOfficials mentioned Test Group briefly. Its treasurer resigned after an audit found irregularities."
SKIPPED_TEXT = "Source: https://news.example/y\nTitle: Skipped Story\n\nThe group's treasurer was replaced after an audit found irregularities in the accounts."


def _seed_screening(client, tmp_path, review_before_continue=False):
    """After the fake search (report A: used, 1 finding), adds: B judged not relevant by the
    model, C skipped by the keyword pre-filter (recorded as such), D unreadable (empty).
    Returns (slug, ids) where ids maps a short name to a document id.

    review_before_continue=True stops the initial search job at 'awaiting_review'
    (before A's finding is extracted) instead of running it through to 'done' -- for
    tests of screening actions taken during that pause."""
    from triage.config import load_project_config
    from triage.entity_scan import scan_for_entities
    from triage.ingestion.loader import load_reports
    from triage.schema import RelevanceResult

    resp = _submit_search(client, review_before_continue=review_before_continue)
    slug = resp.get_json()["project"]
    _wait_for_job(
        client, resp.get_json()["job_id"],
        statuses=("awaiting_review",) if review_before_continue else ("done", "error"),
    )
    project = tmp_path / "web-projects" / slug
    (project / "reports" / "b-notrel.txt").write_text(NOT_RELEVANT_TEXT, encoding="utf-8")
    (project / "reports" / "c-skipped.txt").write_text(SKIPPED_TEXT, encoding="utf-8")
    (project / "reports" / "d-empty.txt").write_text("", encoding="utf-8")
    config = load_project_config(project / "project.yaml")

    with TriageStore(project / "triage.db") as store:
        for doc in load_reports(project / "reports"):
            store.insert_document(doc)
        ids = {d["filename"]: d["id"] for d in store.all_documents()}
        b_text = NOT_RELEVANT_TEXT
        store.insert_relevance_verdict(
            ids["b-notrel.txt"],
            RelevanceResult.model_validate({"document_relevant": False, "entities": [
                {"entity_name": "Test Group", "mentioned": True, "indicators_touched": [],
                 "reason": "Mentions the group only in passing."}]}),
            model_version="test", project_config_hash=config.config_hash(),
            entity_scan_hits=scan_for_entities(b_text, config),
        )
        store.insert_relevance_verdict_fastpath(
            ids["c-skipped.txt"], scan_for_entities(SKIPPED_TEXT, config), project_config_hash=config.config_hash()
        )
    a = next(name for name in ids if name.startswith("tavily-"))
    return slug, {"a": ids[a], "b": ids["b-notrel.txt"], "c": ids["c-skipped.txt"], "d": ids["d-empty.txt"]}


def test_screening_lists_every_report_with_its_outcome_and_the_models_reasoning(client, tmp_path):
    slug, ids = _seed_screening(client, tmp_path)

    data = client.get(f"/api/projects/{slug}/screening").get_json()

    assert data["funnel"] == {
        "skipped": 1, "not_relevant": 1, "unjudged": 0, "unreadable": 1, "no_findings": 0, "used": 1, "total": 4,
    }
    # Cases needing a look come first: skipped, not relevant, unreadable, then used.
    assert [r["document_id"] for r in data["reports"]] == [ids["c"], ids["b"], ids["d"], ids["a"]]

    by_id = {r["document_id"]: r for r in data["reports"]}
    skipped, notrel, empty, used = by_id[ids["c"]], by_id[ids["b"]], by_id[ids["d"]], by_id[ids["a"]]
    assert (skipped["outcome"], skipped["action"], skipped["title"]) == ("skipped", "ask_model", "Skipped Story")
    assert skipped["origin"] == "upload"
    assert (notrel["outcome"], notrel["action"]) == ("not_relevant", "include")
    assert notrel["reason"] == "Mentions the group only in passing."
    assert notrel["mentions"][0]["mentioned"] is True and notrel["mentions"][0]["indicators_touched"] == []
    assert (empty["outcome"], empty["action"]) == ("unreadable", None)
    assert (used["outcome"], used["action"], used["finding_count"], used["origin"]) == ("used", None, 1, "search")
    assert used["indicators_touched"] == ["financial_health"] and used["finding_indicators"] == ["financial_health"]

    assert data["searches"] == {"runs": 1, "fetched": 1, "discarded_too_short": 0}
    assert data["keyword_prefilter"] is False
    assert [i["slug"] for i in data["indicators"]] == ["financial_health"]
    assert data["indicators"][0]["description"] == "Evidence of funding."
    assert data["entities"] == [{"name": "Test Group", "aliases": []}]


@pytest.mark.parametrize("body,fragment", [
    ({"action": "nope", "document_ids": [1]}, "action must be"),
    ({"action": "ask_model", "document_ids": []}, "non-empty list"),
    ({"action": "ask_model", "document_ids": ["x"]}, "non-empty list"),
    ({"action": "ask_model", "document_ids": [999999]}, "Unknown report"),
])
def test_recheck_rejects_malformed_requests(client, tmp_path, body, fragment):
    slug, _ids = _seed_screening(client, tmp_path)
    resp = client.post(f"/api/projects/{slug}/screening/recheck", json=body)
    assert resp.status_code == 400 and fragment in resp.get_json()["error"]


def test_recheck_refuses_an_action_that_doesnt_apply_to_the_reports_state(client, tmp_path):
    slug, ids = _seed_screening(client, tmp_path)

    def post(action, key):
        return client.post(f"/api/projects/{slug}/screening/recheck", json={"action": action, "document_ids": [ids[key]]})

    assert post("ask_model", "a").status_code == 400      # already used
    assert post("ask_model", "b").status_code == 400      # the model already read it and said no
    assert post("include", "c").status_code == 400        # never read by the model: ask it, don't override it
    assert post("include", "d").status_code == 400        # unreadable
    assert post("include", "a").status_code == 400


def test_recheck_is_refused_while_another_run_is_in_progress(client, tmp_path, monkeypatch):
    slug, ids = _seed_screening(client, tmp_path)
    monkeypatch.setattr(jobs, "active_job_id", lambda project_dir: "busy-job")

    resp = client.post(f"/api/projects/{slug}/screening/recheck", json={"action": "ask_model", "document_ids": [ids["c"]]})

    assert resp.status_code == 409 and resp.get_json()["job_id"] == "busy-job"


def _finding_script(quote, assessment):
    return [
        {"tool": EXTRACTION_TOOL_NAME, "input": {"datapoints": [{
            "entity_name": "Test Group", "indicator_name": "financial_health",
            "assessment": assessment, "evidence_quote": quote}]}},
        {"tool": VERIFICATION_TOOL_NAME, "input": {"verdicts": [{"index": 0, "verdict": "supported", "note": ""}]}},
        {"tool": SUMMARY_TOOL_NAME, "input": {"summary": "Updated roll-up."}},
    ]


def test_asking_the_model_about_a_skipped_report_can_turn_it_into_findings(client, tmp_path, monkeypatch):
    slug, ids = _seed_screening(client, tmp_path)
    script = [{"tool": RELEVANCE_TOOL_NAME, "input": {
        "document_relevant": True,
        "entities": [{"entity_name": "Test Group", "mentioned": True, "indicators_touched": ["financial_health"],
                      "reason": "Discusses irregularities in the accounts."}]}}]
    script += _finding_script("audit found irregularities in the accounts", "An audit found irregularities in the accounts.")
    fake = FakeClient(script)
    monkeypatch.setattr(jobs, "get_client", lambda: fake)

    resp = client.post(f"/api/projects/{slug}/screening/recheck", json={"action": "ask_model", "document_ids": [ids["c"]]})
    assert resp.status_code == 200
    job = _wait_for_job(client, resp.get_json()["job_id"])
    assert job["status"] == "done" and job["failures"] == [], job

    report = next(r for r in client.get(f"/api/projects/{slug}/screening").get_json()["reports"] if r["document_id"] == ids["c"])
    assert (report["outcome"], report["finding_count"], report["verdict_source"]) == ("used", 1, "llm")
    assert report["reason"] == "Discusses irregularities in the accounts."
    overview = client.get(f"/api/projects/{slug}/overview").get_json()
    assert overview["stats"]["datapoints_total"] == 2   # the original report's finding + this one


def test_including_a_not_relevant_report_extracts_from_it_and_keeps_the_original_verdict(client, tmp_path, monkeypatch):
    slug, ids = _seed_screening(client, tmp_path)
    fake = FakeClient(_finding_script("treasurer resigned after an audit found irregularities",
                                      "The treasurer resigned after an audit."))
    monkeypatch.setattr(jobs, "get_client", lambda: fake)

    resp = client.post(f"/api/projects/{slug}/screening/recheck", json={"action": "include", "document_ids": [ids["b"]]})
    job = _wait_for_job(client, resp.get_json()["job_id"])
    assert job["status"] == "done" and job["failures"] == [], job

    report = next(r for r in client.get(f"/api/projects/{slug}/screening").get_json()["reports"] if r["document_id"] == ids["b"])
    assert (report["outcome"], report["finding_count"]) == ("used", 1)
    assert report["included_by_analyst"] is True and report["verdict_source"] == "analyst_override"
    assert report["prior_source"] == "llm" and report["overridden_at"]
    # The model's own reasoning is still there for the analyst to see.
    assert report["reason"] == "Mentions the group only in passing."
    assert all(call["tool_choice"]["name"] != RELEVANCE_TOOL_NAME for call in fake.calls)   # no relevance re-ask


def test_including_a_report_the_model_finds_nothing_in_says_so_instead_of_pretending(client, tmp_path, monkeypatch):
    slug, ids = _seed_screening(client, tmp_path)
    monkeypatch.setattr(jobs, "get_client", lambda: FakeClient([{"tool": EXTRACTION_TOOL_NAME, "input": {"datapoints": []}}]))

    resp = client.post(f"/api/projects/{slug}/screening/recheck", json={"action": "include", "document_ids": [ids["b"]]})
    assert _wait_for_job(client, resp.get_json()["job_id"])["status"] == "done"

    report = next(r for r in client.get(f"/api/projects/{slug}/screening").get_json()["reports"] if r["document_id"] == ids["b"])
    assert (report["outcome"], report["finding_count"], report["included_by_analyst"]) == ("no_findings", 0, True)
