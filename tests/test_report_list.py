"""The Findings tab's report list: one row per report with a matching finding."""

from pathlib import Path

import pytest

from triage.config import load_project_config
from triage.db.store import TriageStore
from triage.ingestion.loader import load_reports
from triage.schema import Datapoint, GroundingStatus, VerificationStatus
from triage.webapp.app import create_app

FIXTURE_YAML = Path(__file__).parent / "fixtures" / "sample_project" / "project.yaml"
ENTITY = "Group Alpha"

REPORTS = {
    # filename: (outlet host, title, Published header)
    "a.txt": ("alpha-news.com", "Alpha funds dry up", "Sat, 26 Sep 2026 16:00:00 GMT"),
    "b.txt": ("beta-wire.com", "Leadership shake-up at Alpha", "Mon, 28 Sep 2026 09:00:00 GMT"),
    "c.txt": ("charlie-post.com", "Quiet week", "Tue, 01 Sep 2026 09:00:00 GMT"),
}

# filename -> [(indicator, verification, assessment, quote)]
FINDINGS = {
    "a.txt": [
        ("financial_health", VerificationStatus.SUPPORTED, "Funding fell sharply.", "funds dried up"),
        ("financial_health", VerificationStatus.OVERSTATED, "Funding collapsed entirely.", "funding is gone"),
    ],
    "b.txt": [("leadership", VerificationStatus.SUPPORTED, "A commander was replaced.", "replaced the commander")],
    "c.txt": [("financial_health", VerificationStatus.SUPPORTED, "Small donation received.", "a small donation")],
}


@pytest.fixture
def http(tmp_path):
    projects = tmp_path / "web-projects"
    project = projects / "test-project"
    reports = project / "reports"
    reports.mkdir(parents=True)
    (project / "project.yaml").write_text(FIXTURE_YAML.read_text(encoding="utf-8"), encoding="utf-8")
    for name, (host, title, published) in REPORTS.items():
        (reports / name).write_text(
            f"Source: https://{host}/story\nTitle: {title}\nPublished: {published}\n\nBody text of {name}. " * 2,
            encoding="utf-8",
        )
    config = load_project_config(project / "project.yaml")
    ids = {}
    with TriageStore(project / "triage.db") as store:
        store.init_db()
        for doc in load_reports(reports):
            doc_id = store.insert_document(doc)
            dps = [
                Datapoint(entity_name=ENTITY, indicator_name=ind, assessment=a, evidence_quote=q,
                          grounding_status=GroundingStatus.CONFIRMED, verification_status=v)
                for ind, v, a, q in FINDINGS[doc.filename]
            ]
            ids[doc.filename] = store.insert_datapoints(
                doc_id, dps, model_version="test", project_config_hash=config.config_hash())
    client = create_app(projects).test_client()
    client.finding_ids = ids
    client.db_path = project / "triage.db"
    return client


def _list(http, query=""):
    resp = http.get(f"/api/projects/test-project/report-list{query}")
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp.get_json()


def _titles(body):
    return [r["title"] for r in body["reports"]]


def test_lists_every_report_with_findings_and_whole_report_progress(http):
    body = _list(http)
    assert body["totals"] == {"reports": 3, "findings": 4}
    first = next(r for r in body["reports"] if r["title"] == "Alpha funds dry up")
    assert first["outlet"] == "alpha-news.com"
    assert (first["total"], first["matching"], first["reviewed"], first["flagged_unreviewed"]) == (2, 2, 0, 1)
    assert first["finding_ids"] == http.finding_ids["a.txt"]
    assert first["indicators"] == ["Financial health"]


def test_needs_review_sort_puts_reports_with_flagged_findings_first_then_newest(http):
    # a.txt has an unreviewed flagged finding; b.txt and c.txt only unreviewed supported ones.
    assert _titles(_list(http)) == ["Alpha funds dry up", "Leadership shake-up at Alpha", "Quiet week"]
    # Reviewing everything in the first report sends it to the bottom.
    for fid in http.finding_ids["a.txt"]:
        TriageStore(http.db_path).set_review(fid, "confirmed", "")
    assert _titles(_list(http))[-1] == "Alpha funds dry up"


def test_other_sorts(http):
    assert _titles(_list(http, "?sort=newest")) == ["Leadership shake-up at Alpha", "Alpha funds dry up", "Quiet week"]
    assert _titles(_list(http, "?sort=outlet")) == ["Alpha funds dry up", "Leadership shake-up at Alpha", "Quiet week"]
    assert http.get("/api/projects/test-project/report-list?sort=bogus").status_code == 400


def test_filters_apply_to_findings_but_progress_stays_whole_report(http):
    body = _list(http, "?verification=overstated")
    assert _titles(body) == ["Alpha funds dry up"]
    report = body["reports"][0]
    assert report["matching"] == 1 and report["total"] == 2        # 1 of the report's 2 findings match
    assert report["finding_ids"] == http.finding_ids["a.txt"][1:]

    assert _titles(_list(http, "?indicator=leadership")) == ["Leadership shake-up at Alpha"]


def test_review_filter(http):
    TriageStore(http.db_path).set_review(http.finding_ids["b.txt"][0], "dismissed", "")
    assert _titles(_list(http, "?review=dismissed")) == ["Leadership shake-up at Alpha"]
    assert "Leadership shake-up at Alpha" not in _titles(_list(http, "?review=unreviewed"))


def test_search_matches_title_outlet_assessment_and_quote(http):
    assert _titles(_list(http, "?q=beta-wire")) == ["Leadership shake-up at Alpha"]        # outlet
    assert _titles(_list(http, "?q=quiet")) == ["Quiet week"]                                # title
    assert _titles(_list(http, "?q=commander")) == ["Leadership shake-up at Alpha"]         # assessment
    assert _titles(_list(http, "?q=small donation")) == ["Quiet week"]                       # quote
    assert _list(http, "?q=zzz-no-such-thing")["reports"] == []


def test_document_endpoint_returns_a_span_for_each_findings_quote(tmp_path):
    projects = tmp_path / "web-projects"
    project = projects / "test-project"
    (project / "reports").mkdir(parents=True)
    (project / "project.yaml").write_text(FIXTURE_YAML.read_text(encoding="utf-8"), encoding="utf-8")
    body = "The MEK\u2019s Resistance Units grew.\n\nSecond paragraph about funding. Nothing else."
    (project / "reports" / "x.txt").write_text(f"Source: https://x.com/s\nTitle: X\nPublished: Mon, 28 Sep 2026 09:00:00 GMT\n\n{body}", encoding="utf-8")
    config = load_project_config(project / "project.yaml")
    with TriageStore(project / "triage.db") as store:
        store.init_db()
        doc = load_reports(project / "reports")[0]
        doc_id = store.insert_document(doc)
        ids = store.insert_datapoints(doc_id, [
            # straight apostrophe in the quote, curly one in the report: still locatable
            Datapoint(entity_name=ENTITY, indicator_name="leadership", assessment="a", evidence_quote="the MEK's Resistance Units grew",
                      grounding_status=GroundingStatus.CONFIRMED, verification_status=VerificationStatus.SUPPORTED),
            Datapoint(entity_name=ENTITY, indicator_name="leadership", assessment="b", evidence_quote="never said anywhere in the text at all",
                      grounding_status=GroundingStatus.NOT_FOUND, verification_status=VerificationStatus.SUPPORTED),
        ], model_version="test", project_config_hash=config.config_hash())

    got = create_app(projects).test_client().get(f"/api/projects/test-project/documents/{doc_id}").get_json()
    start, end = got["spans"][str(ids[0])]
    assert got["body"][start:end] == "The MEK\u2019s Resistance Units grew"
    assert got["spans"][str(ids[1])] is None


# --- findings grouped by indicator within a report --------------------------------------------


def test_each_report_lists_its_findings_grouped_by_indicator(http):
    body = _list(http)
    first = next(r for r in body["reports"] if r["title"] == "Alpha funds dry up")
    assert first["group_total"] == 1 and first["group_reviewed"] == 0
    [group] = first["groups"]
    assert group["slug"] == "financial_health" and group["indicator"] == "Financial health"
    assert group["finding_ids"] == http.finding_ids["a.txt"]
    assert (group["total"], group["reviewed"], group["flagged_unreviewed"]) == (2, 0, 1)


def test_groups_follow_the_projects_indicator_order_and_whole_group_counts_ignore_filters(http):
    # a second indicator in the first report, so it has two groups
    with TriageStore(http.db_path) as store:
        doc_id = store.conn.execute("select document_id from datapoints limit 1").fetchone()[0]
        store.insert_datapoints(doc_id, [
            Datapoint(entity_name=ENTITY, indicator_name="leadership", assessment="L", evidence_quote="l",
                      grounding_status=GroundingStatus.CONFIRMED, verification_status=VerificationStatus.SUPPORTED),
            *[Datapoint(entity_name=ENTITY, indicator_name="financial_health", assessment=a, evidence_quote=q,
                        grounding_status=GroundingStatus.CONFIRMED, verification_status=v)
              for _i, v, a, q in FINDINGS["a.txt"]],
        ], model_version="test", project_config_hash="x")
    body = _list(http, "?verification=overstated")
    report = next(r for r in body["reports"] if r["title"] == "Alpha funds dry up")
    assert report["group_total"] == 2                              # whole report: 2 indicators...
    assert [g["slug"] for g in report["groups"]] == ["financial_health"]   # ...but only one has a match
    assert report["groups"][0]["total"] == 2 and len(report["groups"][0]["finding_ids"]) == 1
    both = next(r for r in _list(http)["reports"] if r["title"] == "Alpha funds dry up")
    assert [g["slug"] for g in both["groups"]] == ["financial_health", "leadership"]  # project.yaml order


def test_group_reviewed_counts_a_group_only_when_every_finding_in_it_is_decided(http):
    a_ids = http.finding_ids["a.txt"]
    TriageStore(http.db_path).set_review(a_ids[0], "confirmed", "")
    report = next(r for r in _list(http)["reports"] if r["title"] == "Alpha funds dry up")
    assert report["group_reviewed"] == 0           # one of the group's two findings still undecided
    TriageStore(http.db_path).set_review(a_ids[1], "dismissed", "")
    report = next(r for r in _list(http)["reports"] if r["title"] == "Alpha funds dry up")
    assert report["group_reviewed"] == 1


# --- deciding without touching the analyst's notes --------------------------------------------


def test_a_decision_with_no_note_keeps_the_existing_note(http):
    fid = http.finding_ids["a.txt"][0]
    review = f"/api/projects/test-project/findings/{fid}/review"
    http.post(review, json={"status": "confirmed", "note": "checked against the original"})
    http.post(review, json={"status": "dismissed"})                  # no note key
    bulk = http.post("/api/projects/test-project/findings/bulk-review", json={"ids": [fid], "status": "confirmed"})
    assert bulk.status_code == 200
    rows = http.get("/api/projects/test-project/findings?document_id=%d&page_size=50" % _doc_id(http, fid)).get_json()["findings"]
    assert next(r for r in rows if r["id"] == fid)["review_note"] == "checked against the original"
    # an explicit note (even empty) still replaces it
    http.post(review, json={"status": "confirmed", "note": ""})
    rows = http.get("/api/projects/test-project/findings?document_id=%d&page_size=50" % _doc_id(http, fid)).get_json()["findings"]
    assert next(r for r in rows if r["id"] == fid)["review_note"] == ""


def _doc_id(http, finding_id):
    with TriageStore(http.db_path) as store:
        return store.conn.execute("select document_id from datapoints where id = ?", (finding_id,)).fetchone()[0]
