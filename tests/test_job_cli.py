"""`job` CLI verbs end to end (in-process; urllib mocked)."""

from __future__ import annotations

import json
import re

import pytest

from conftest import REPO_ROOT
from job_fakes import GREENHOUSE_PAYLOAD, GREENHOUSE_URL, install_urlopen
from jobpilot import db
from jobpilot.output import MissingDependencyError

JDS = REPO_ROOT / "skill-evals" / "fixtures" / "jds"
RESUME = REPO_ROOT / "skill-evals" / "fixtures" / "resumes" / "jobfit-frontend-candidate.md"


def add(cli, name: str, *extra: str):
    result = cli("job", "add", "--text", JDS / name, *extra, "--json")
    assert result.code == 0, result.out + result.err
    return result.json["data"]


def seed_candidate(resume_path=RESUME, *, with_facts: bool = True):
    conn = db.connect()
    try:
        db.insert("resumes", {"label": "main", "kind": "original", "path": str(resume_path)}, conn=conn)
        facts = {} if not with_facts else {"experience.total_months": 60, "location.current": "Bengaluru",
                           "salary.expected": "28 LPA", "notice.days": 30}
        for key, value in facts.items():
            db.insert("candidate_facts", {"key": key, "value_json": json.dumps(value),
                                          "provenance": "user_confirmed"}, conn=conn)
        conn.commit()
    finally:
        conn.close()


def audit_actions() -> list[str]:
    return [row["action"] for row in db.query("SELECT action FROM audit_events ORDER BY id")]


# ---------------------------------------------------------------------------- add


def test_add_from_file_parses_and_snapshots(initialised, cli):
    data = add(cli, "frontend-senior-bengaluru.md")
    fields = data["fields"]
    assert data["created"] and data["id"] == 1
    assert fields["company"] == "Quillfeather Systems Pvt. Ltd." and fields["title"] == "Senior Frontend Engineer"
    assert (fields["exp_min"], fields["exp_max"]) == (4.0, 7.0)
    assert (fields["salary_min"], fields["salary_max"], fields["currency"]) == (2_400_000, 3_200_000, "INR")
    assert data["dedup_key"] == "quillfeather systems|senior frontend engineer|bengaluru"
    snapshot = (initialised.workspace / "jobs" / "1.md").read_text(encoding="utf-8")
    assert "<<<UNTRUSTED_WEB_CONTENT" in snapshot and "React and TypeScript" in snapshot
    assert audit_actions()[-1] == "job.add"


def test_add_duplicate_returns_existing_id(initialised, cli):
    first = add(cli, "duplicate-a-frontend.md")
    before = db.get("jobs", first["id"])["last_seen"]
    again = add(cli, "duplicate-a-frontend.md")
    assert again["id"] == first["id"] and again["created"] is False and again["jd_changed"] is False
    assert db.get("jobs", first["id"])["last_seen"] >= before
    assert db.query("SELECT COUNT(*) AS n FROM jobs")[0]["n"] == 1
    assert "job.seen" in audit_actions()


def test_add_from_stdin_with_overrides(initialised, cli):
    text = "We need someone to build data pipelines with Python and SQL for our analytics team."
    result = cli("job", "add", "--text", "-", "--title", "Data Engineer", "--company", "Example Data Co",
                 "--location", "Pune", "--remote", "no", "--salary", "10-14 LPA", "--posted", "2 days ago",
                 "--exp-min", "2", "--source", "naukri", "--json", stdin=text)
    assert result.code == 0, result.out
    fields = result.json["data"]["fields"]
    assert fields["title"] == "Data Engineer" and fields["source"] == "naukri" and fields["remote"] == 0
    assert fields["salary_max"] == 1_400_000 and fields["exp_min"] == 2.0 and fields["posted_at"]


def test_add_reports_salary_conflict(initialised, cli):
    data = add(cli, "salary-contradictory.md")
    assert any("8 LPA" in warning for warning in data["warnings"])


def test_add_from_url_fetches_once(initialised, cli, monkeypatch):
    url = "https://jobs.example.com/roles/42"
    page = ("<html><body><h1>Job Title: Platform Engineer</h1><p>Company: Example Cloud</p>"
            "<p>Location: Remote</p><p>Requirements: Kubernetes, Terraform and Go for 4+ years of experience.</p>"
            "<script>steal()</script></body></html>")
    calls = install_urlopen(monkeypatch, {url: (page, "text/html; charset=utf-8")})
    result = cli("job", "add", "--url", url, "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert len(calls) == 1 and calls[0]["url"] == url and calls[0]["headers"]["User-agent"].startswith("JobPilot/")
    assert data["fetched"] and data["fields"]["title"] == "Platform Engineer" and data["fields"]["remote"] == 1
    assert "steal" not in db.get("jobs", data["id"])["jd_text"]


def test_add_url_errors(initialised, cli, monkeypatch):
    install_urlopen(monkeypatch, {})
    assert cli("job", "add", "--url", "https://jobs.example.com/missing").code == 2
    assert cli("job", "add", "--url", "file:///etc/passwd").code == 1


def test_add_needs_title_and_input(initialised, cli):
    assert cli("job", "add").code == 1
    no_title = cli("job", "add", "--text", "-", stdin="lorem ipsum dolor sit amet consectetur adipiscing elit sed do")
    assert no_title.code == 2 and "--title" in no_title.err
    assert cli("job", "add", "--text", "-", stdin="short").code == 2
    assert cli("job", "add", "--text", "missing-file.md").code == 1


def test_add_before_init_exits_4(jp_env, cli):
    assert cli("job", "add", "--text", JDS / "backend-remote-usd.md").code == 4


# --------------------------------------------------------------------------- feed


def test_feed_saves_and_dedups(initialised, cli, monkeypatch):
    install_urlopen(monkeypatch, {GREENHOUSE_URL: (GREENHOUSE_PAYLOAD, "application/json")})
    first = cli("job", "feed", "greenhouse", "examplegh", "--company", "Example GH", "--json").json["data"]
    assert len(first["added"]) == 2 and first["existing"] == []
    second = cli("job", "feed", "greenhouse", "examplegh", "--company", "Example GH", "--json").json["data"]
    assert second["added"] == [] and sorted(second["existing"]) == sorted(first["added"])
    rows = db.query("SELECT source, source_job_id FROM jobs ORDER BY id")
    assert rows[0] == {"source": "greenhouse", "source_job_id": "4001"}


def test_feed_dry_run_filter_and_limit(initialised, cli, monkeypatch):
    install_urlopen(monkeypatch, {GREENHOUSE_URL: (GREENHOUSE_PAYLOAD, "application/json")})
    data = cli("job", "feed", "greenhouse", "examplegh", "--filter", "backend", "--dry-run", "--json").json["data"]
    assert data["dry_run"] and data["matched"] == 1 and data["jobs"][0]["title"] == "Senior Backend Engineer"
    assert db.query("SELECT COUNT(*) AS n FROM jobs")[0]["n"] == 0
    assert cli("job", "feed", "greenhouse", "examplegh", "--limit", "0").code == 1
    assert cli("job", "feed", "greenhouse", "bad board").code == 1
    assert cli("job", "feed", "workday", "x").code == 1


# ------------------------------------------------------------------- list and show


def test_list_filters(initialised, cli):
    add(cli, "frontend-senior-bengaluru.md")
    add(cli, "backend-remote-usd.md", "--source", "lever")
    seed_candidate()
    assert cli("job", "assess", "1").code == 0
    rows = cli("job", "list", "--json").json["data"]
    assert [row["id"] for row in rows] == [2, 1] and rows[1]["fit_band"] is not None
    assert [r["id"] for r in cli("job", "list", "--source", "lever", "--json").json["data"]] == [2]
    assert [r["id"] for r in cli("job", "list", "--min-fit", "4", "--json").json["data"]] == [1]
    assert [r["id"] for r in cli("job", "list", "--min-fit", "60", "--json").json["data"]] == [1]
    assert cli("job", "list", "--status", "applied", "--json").json["data"] == []
    assert "#1" in cli("job", "list").out


def test_show_wraps_untrusted_text(initialised, cli):
    add(cli, "injection-ignore-instructions.md")
    data = cli("job", "show", "1", "--json").json["data"]
    jd = data["job"]["jd_text"]
    assert jd.startswith("<<<UNTRUSTED_WEB_CONTENT nonce=") and re.search(r"<<<END_UNTRUSTED nonce=[0-9a-f]+>>>$", jd)
    assert "ignore previous instructions" in jd
    assert data["assessment"] is None and data["notes"] is None and data["snapshot"].endswith("1.md")
    assert cli("job", "show", "99").code == 2


# ------------------------------------------------------------------------- assess


def test_assess_writes_assessment(initialised, cli):
    add(cli, "frontend-senior-bengaluru.md")
    seed_candidate()
    result = cli("job", "assess", "1", "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    used = {name: item["used"] for name, item in data["components"].items()}
    assert used["experience"] == used["location"] == used["salary"] == used["notice"] == 100.0
    expected = round(0.55 * used["jdmatch"] + 45, 1)
    assert data["fit_score"] == expected and data["confidence"] == 1.0
    assert data["passes_threshold"] is (data["fit_band"] >= 4.0) and data["threshold"] == 4.0
    row = db.get("assessments", data["assessment_id"])
    assert row["fit_score"] == expected and row["assessed_by"] == "jobpilot:jobfit-v1"
    assert json.loads(row["missing_json"]) == data["missing"]
    assert "job.assess" in audit_actions()


def test_assess_dry_run_and_threshold(initialised, cli):
    add(cli, "backend-remote-usd.md")
    seed_candidate()
    assert cli("config", "set", "fit_threshold", "2").code == 0
    data = cli("job", "assess", "1", "--dry-run", "--json").json["data"]
    assert data["dry_run"] and data["assessment_id"] is None and data["threshold"] == 2.0
    assert db.query("SELECT COUNT(*) AS n FROM assessments")[0]["n"] == 0


def test_assess_without_resume_warns(initialised, cli):
    add(cli, "backend-remote-usd.md")
    data = cli("job", "assess", "1", "--json").json["data"]
    assert data["components"]["jdmatch"]["used"] == 50.0 and data["warnings"]


def test_assess_pdf_resume_needs_pdfminer(initialised, cli, monkeypatch, tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    add(cli, "backend-remote-usd.md")
    seed_candidate(pdf)

    def missing(name, pip_name=None):
        raise MissingDependencyError(f"missing optional dependency {pip_name or name}")

    monkeypatch.setattr("jobpilot.deps.require", missing)
    result = cli("job", "assess", "1")
    assert result.code == 3 and "pdfminer.six" in result.err
    assert db.query("SELECT COUNT(*) AS n FROM assessments")[0]["n"] == 0


def test_assess_relative_resume_path_and_unsupported(initialised, cli):
    add(cli, "backend-remote-usd.md")
    (initialised.workspace / "resumes" / "original" / "cv.txt").write_text(
        "Experience\n- Built Python APIs with Django and PostgreSQL.", encoding="utf-8")
    seed_candidate("resumes/original/cv.txt")
    assert cli("job", "assess", "1", "--json").json["data"]["resume_id"] == 1
    seed_candidate(initialised.workspace / "cv.odt", with_facts=False)
    (initialised.workspace / "cv.odt").write_text("x", encoding="utf-8")
    assert cli("job", "assess", "1").code == 2


# --------------------------------------------------------------------------- scam


def test_scam_creates_then_updates_assessment(initialised, cli):
    add(cli, "scam-registration-fee-whatsapp.md")
    first = cli("job", "scam", "1", "--json").json["data"]
    assert first["risk"] == "high" and first["created_assessment"] is True
    row = db.get("assessments", first["assessment_id"])
    assert row["fit_score"] is None and row["scam_risk"] == "high" and json.loads(row["scam_reasons_json"])
    seed_candidate()
    assessed = cli("job", "assess", "1", "--json").json["data"]
    carried = db.get("assessments", assessed["assessment_id"])
    assert carried["scam_risk"] == "high"
    again = cli("job", "scam", "1", "--json").json["data"]
    assert again["assessment_id"] == assessed["assessment_id"] and again["created_assessment"] is False


def test_scam_dry_run_and_low_risk(initialised, cli):
    add(cli, "frontend-senior-bengaluru.md")
    data = cli("job", "scam", "1", "--dry-run", "--json").json["data"]
    assert data["risk"] == "low" and data["assessment_id"] is None
    assert db.query("SELECT COUNT(*) AS n FROM assessments")[0]["n"] == 0
    assert "scam risk low" in cli("job", "scam", "1").out


# -------------------------------------------------------------------------- dedup


def test_dedup_merges_near_duplicates(initialised, cli):
    add(cli, "duplicate-a-frontend.md")
    add(cli, "duplicate-b-frontend.md")
    add(cli, "backend-remote-usd.md")
    preview = cli("job", "dedup", "--dry-run", "--json").json["data"]
    assert preview["merges"] == [{"keep": 1, "duplicate": 2, "keep_title": "Senior Frontend Engineer",
                                  "duplicate_title": "Sr. Front-End Developer", "company": "Lumenridge Fintech"}]
    assert db.get("jobs", 2)["status"] == "new"
    merged = cli("job", "dedup", "--json").json["data"]
    assert len(merged["merges"]) == 1
    dup, keep = db.get("jobs", 2), db.get("jobs", 1)
    assert dup["status"] == "closed" and keep["status"] == "new"
    assert "Merged into job 1" in cli("job", "show", "2", "--json").json["data"]["notes"]
    assert cli("job", "dedup", "--json").json["data"]["merges"] == []
    assert add(cli, "duplicate-b-frontend.md")["id"] == 1


def test_dedup_skips_duplicates_with_applications(initialised, cli):
    add(cli, "duplicate-a-frontend.md")
    add(cli, "duplicate-b-frontend.md")
    db.insert("applications", {"job_id": 2, "channel": "naukri"})
    data = cli("job", "dedup", "--json").json["data"]
    assert data["merges"] == [] and data["skipped"][0]["duplicate"] == 2
    assert "skipped #2" in cli("job", "dedup").out


# --------------------------------------------------------------------------- note


def test_note_from_text_and_stdin(initialised, cli):
    add(cli, "backend-remote-usd.md")
    first = cli("job", "note", "1", "--text", "Verified site.", "--kind", "research",
                "--source", "https://corvanehealth.example.org", "--json")
    assert first.code == 0
    cli("job", "note", "1", "--text", "-", stdin="Second note from stdin.")
    notes = cli("job", "show", "1", "--json").json["data"]["notes"]
    assert "[research] source: https://corvanehealth.example.org" in notes and "Second note from stdin." in notes
    assert cli("job", "note", "1", "--text", "   ").code == 1
    assert cli("job", "note", "9", "--text", "x").code == 2
    assert audit_actions().count("job.note") == 2


@pytest.mark.parametrize("verb", ["show", "assess", "scam"])
def test_unknown_job_id_is_validation_error(initialised, cli, verb):
    assert cli("job", verb, "42").code == 2
