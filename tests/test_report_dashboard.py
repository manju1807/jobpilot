"""`report dashboard`: one offline, self-contained HTML page of the job search."""

from __future__ import annotations

import json
import re
from datetime import date

import pytest

from jobwise import db
from jobwise.tracker import dashboard, dates

TODAY = date(2026, 3, 15)
STAMP = "2026-03-01T09:00:00Z"
HOSTILE = "<script>alert(1)</script>"
SECRET_NOTE = "call recruiter on 98765 43210"

# (company, title, job status, channel, app status, date_applied, follow_up, history)
APPLIED = (
    ("Acme Widgets", "Frontend Engineer", "applied", "naukri", "interview", "2026-03-02", None,
     ["applied", "shortlisted", "interview"]),
    ("Globex Labs", "React Developer", "applied", "naukri", "rejected", "2026-03-03", None,
     ["applied", "rejected"]),
    (HOSTILE, "UI Engineer", "applied", "linkedin", "applied", "2026-03-04", "2026-03-10",
     ["applied"]),
    ("Umbrella Analytics", "Software Engineer", "applied", "referral", "offer", "2026-03-05", None,
     ["applied", "interview", "offer"]),
    ("Vandelay Imports", "Web Developer", "applied", "linkedin", "viewed", "2026-03-06", "2026-03-15",
     ["applied", "viewed"]),
)
# (company, title, status, fit_band, scam_risk)
OPEN_JOBS = (
    ("Initech", "Platform Engineer", "new", 4.5, "low"),
    ("Hooli", "Backend Engineer", "shortlisted", 3.2, "high"),
    ("Pied Piper", "Data Engineer", "new", None, None),
    ("Closed Co", "Old Role", "closed", 5.0, "low"),
)


def _job(company: str, title: str, status: str) -> int:
    return db.insert("jobs", {"company": company, "title": title, "status": status,
                              "first_seen": STAMP, "last_seen": STAMP})


def _history(app_id: int, steps: list[str]) -> None:
    for index, status in enumerate(steps):
        db.insert("audit_events", {
            "ts": f"2026-03-{index + 2:02d}T10:00:00Z", "actor": "user",
            "action": "app.add" if index == 0 else "app.update",
            "target": f"application:{app_id}", "approval": "user", "result": "ok",
            "details_json": json.dumps({"application_id": app_id, "to": status}),
        })


def _seed_applications() -> list[int]:
    app_ids = []
    for company, title, job_status, channel, status, applied, follow_up, steps in APPLIED:
        app_id = db.insert("applications", {
            "job_id": _job(company, title, job_status), "channel": channel, "status": status,
            "date_applied": applied, "follow_up_date": follow_up, "notes": SECRET_NOTE,
            "created_at": STAMP, "updated_at": STAMP,
        })
        _history(app_id, steps)
        app_ids.append(app_id)
    return app_ids


@pytest.fixture
def seeded(initialised, monkeypatch):
    monkeypatch.setattr(dates, "today", lambda: TODAY)
    app_ids = _seed_applications()
    for company, title, status, band, risk in OPEN_JOBS:
        job_id = _job(company, title, status)
        if band is not None:
            db.insert("assessments", {"job_id": job_id, "fit_score": band * 20, "fit_band": band,
                                      "scam_risk": risk})
    db.insert("interviews", {"application_id": app_ids[0], "stage": "Technical round",
                             "scheduled_at": "2026-03-17T10:00:00Z", "notes": SECRET_NOTE})
    db.insert("interviews", {"application_id": app_ids[3], "stage": "Far future",
                             "scheduled_at": "2026-04-30T10:00:00Z"})
    db.insert("contacts", {"name": "Jane Recruiter", "company": "Acme Widgets",
                           "profile_url": "https://example.com/jane", "notes": "jane@example.com"})
    return initialised


def _section_html(page: str, section_id: str) -> str:
    match = re.search(rf'<section id="{section_id}".*?</section>', page, re.DOTALL)
    assert match, f"section {section_id} missing"
    return match.group(0)


def test_writes_default_path_with_sections(seeded, cli):
    result = cli("report", "dashboard", "--json")
    assert result.code == 0, result.out + result.err
    data = result.json["data"]
    path = seeded.workspace / "reports" / "dashboard.html"
    assert data["path"] == str(path) and path.exists()
    sections = data["sections"]
    assert sections["summary"] == {"saved_jobs": 9, "applications": 5, "interviews": 2, "offers": 1}
    assert sections["funnel"] == {"applied": 5, "responded": 4, "interview": 2, "offer": 1}
    assert sections["by_channel"] == 3
    assert sections["follow_ups_due"] == 2
    assert sections["interviews_next_7_days"] == 1
    assert sections["best_open_jobs"] == 3

    page = path.read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>")
    assert '<meta name="color-scheme" content="light dark">' in page
    assert "prefers-color-scheme: dark" in page and "@media print" in page
    for section_id in ("funnel", "channels", "follow-ups", "interviews", "best-jobs"):
        _section_html(page, section_id)
    assert "Generated <time" in page and "2026-03-15" in page


def test_section_contents(seeded, cli):
    cli("report", "dashboard")
    page = (seeded.workspace / "reports" / "dashboard.html").read_text(encoding="utf-8")
    funnel = _section_html(page, "funnel")
    assert "Viewed or responded" in funnel and "80%" in funnel and "<svg" in funnel
    channels = _section_html(page, "channels")
    assert "Naukri" in channels and "Referral" in channels and "LinkedIn" in channels
    follow_ups = _section_html(page, "follow-ups")
    assert "Vandelay Imports" in follow_ups and "Due today" in follow_ups and "5 days" in follow_ups
    interviews = _section_html(page, "interviews")
    assert "Technical round" in interviews and "Far future" not in interviews
    jobs = _section_html(page, "best-jobs")
    assert jobs.index("Initech") < jobs.index("Hooli") < jobs.index("Pied Piper")
    assert "Closed Co" not in jobs and "Not assessed" in jobs and "High" in jobs


def test_out_path_and_text_output(seeded, cli, tmp_path):
    target = tmp_path / "elsewhere" / "my-dashboard.html"
    result = cli("report", "dashboard", "--out", target)
    assert result.code == 0, result.err
    assert result.out.strip() == f"Wrote {target.resolve()}"
    assert target.exists()
    assert not (seeded.workspace / "reports" / "dashboard.html").exists()


def test_out_folder_is_rejected(seeded, cli, tmp_path):
    assert cli("report", "dashboard", "--out", tmp_path).code == 1


def test_values_are_escaped_and_private_data_left_out(seeded, cli):
    cli("report", "dashboard")
    page = (seeded.workspace / "reports" / "dashboard.html").read_text(encoding="utf-8")
    assert HOSTILE not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script" not in page.lower()
    for private in (SECRET_NOTE, "Jane Recruiter", "jane@example.com", "example.com"):
        assert private not in page


def test_no_external_resources(seeded, cli):
    cli("report", "dashboard")
    page = (seeded.workspace / "reports" / "dashboard.html").read_text(encoding="utf-8").lower()
    assert "http://" not in page and "https://" not in page
    assert "<script" not in page and "<link" not in page and "<img" not in page
    assert "url(" not in page and "@import" not in page and "src=" not in page


def test_render_escapes_every_field():
    data = {
        "generated": "2026-03-15", "applications_total": 1,
        "counts": {"saved_jobs": 1, "applications": 1, "interviews": 1, "offers": 0},
        "funnel": [{"key": "applied", "label": "Applied", "count": 1, "rate": 1.0}],
        "by_channel": [{"channel": HOSTILE, "label": HOSTILE, "sent": 1, "responses": 0,
                        "interviews": 0, "response_rate": 0.0}],
        "follow_ups_due": [{"id": 1, "company": HOSTILE, "title": HOSTILE, "channel": "x",
                            "status": HOSTILE, "follow_up_date": HOSTILE, "days_overdue": 0}],
        "interviews_soon": [{"id": 1, "application_id": 1, "stage": HOSTILE,
                             "scheduled_at": HOSTILE, "company": HOSTILE, "title": HOSTILE}],
        "best_jobs": [{"id": 1, "company": HOSTILE, "title": HOSTILE, "location": HOSTILE,
                       "status": HOSTILE, "fit_band": None, "fit_score": None, "scam_risk": HOSTILE}],
    }
    snapshot = json.dumps(data, sort_keys=True)
    page = dashboard.render_html(data)
    assert "<script" not in page.lower()
    assert json.dumps(data, sort_keys=True) == snapshot  # input not mutated


def test_empty_workspace_shows_next_steps(initialised, cli):
    result = cli("report", "dashboard", "--json")
    assert result.code == 0, result.out
    sections = result.json["data"]["sections"]
    assert sections["summary"] == {"saved_jobs": 0, "applications": 0, "interviews": 0, "offers": 0}
    page = (initialised.workspace / "reports" / "dashboard.html").read_text(encoding="utf-8")
    assert "No applications yet: type /jobwise:import" in page and "/jobwise:job-search" in page
    assert "No follow-ups due" in page
    assert "No interviews in the next 7 days" in page
    assert "No open jobs saved: type /jobwise:job-intake" in page
    assert "<table" not in page


def test_only_unsent_applications(initialised, cli):
    _job("Hooli", "Engineer", "shortlisted")
    db.insert("applications", {"job_id": 1, "channel": "linkedin", "status": "to_apply",
                               "created_at": STAMP, "updated_at": STAMP})
    cli("report", "dashboard")
    page = (initialised.workspace / "reports" / "dashboard.html").read_text(encoding="utf-8")
    assert "Nothing sent yet" in _section_html(page, "funnel")


def test_audit_event_logged(seeded, cli):
    cli("report", "dashboard")
    rows = db.query("SELECT target FROM audit_events WHERE action = 'report.dashboard'")
    assert rows and rows[0]["target"].endswith("dashboard.html")


def test_not_initialised(jp_env, cli):
    result = cli("report", "dashboard", "--json")
    assert result.code == 4
    assert result.json["ok"] is False
