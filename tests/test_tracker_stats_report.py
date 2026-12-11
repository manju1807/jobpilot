"""`app stats` and `report weekly` on a fixed, fictional dataset (package D)."""

from __future__ import annotations

import json
from datetime import date

import pytest

from jobpilot import db
from jobpilot.tracker import dates

TODAY = date(2026, 3, 15)  # Sunday of ISO week 2026-W11 (Mon 9 March)

# (company, title, channel, status, date_applied, follow_up, exp_min, history[(day, status)])
DATASET = (
    ("Acme Widgets", "Frontend Engineer", "naukri", "interview", "2026-03-02", None, 2,
     [("2026-03-02", "applied"), ("2026-03-06", "shortlisted"), ("2026-03-10", "interview")]),
    ("Globex Labs", "Senior React Developer", "naukri", "rejected", "2026-03-03", None, 5,
     [("2026-03-03", "applied"), ("2026-03-05", "rejected")]),
    ("Initech Systems", "UI Engineer", "linkedin", "applied", "2026-03-04", "2026-03-20", 3,
     [("2026-03-04", "applied")]),
    ("Umbrella Analytics", "Software Engineer", "referral", "offer", "2026-03-09", None, 3,
     [("2026-03-09", "applied"), ("2026-03-11", "interview"), ("2026-03-13", "offer")]),
    ("Hooli Cloud", "Platform Engineer", "linkedin", "to_apply", None, None, None, []),
    ("Vandelay Imports", "Web Developer", "linkedin", "viewed", "2026-03-10", "2026-03-14", 2,
     [("2026-03-10", "applied"), ("2026-03-12", "viewed")]),
)


@pytest.fixture
def dataset(initialised, monkeypatch):
    monkeypatch.setattr(dates, "today", lambda: TODAY)
    for company, title, channel, status, applied, follow_up, exp_min, history in DATASET:
        stamp = f"{applied or '2026-03-12'}T09:00:00Z"
        job = db.insert("jobs", {"company": company, "title": title, "source": channel,
                                 "exp_min": exp_min, "status": "applied",
                                 "first_seen": stamp, "last_seen": stamp})
        app = db.insert("applications", {"job_id": job, "channel": channel, "status": status,
                                         "date_applied": applied, "follow_up_date": follow_up,
                                         "created_at": stamp, "updated_at": stamp})
        for index, (day, reached) in enumerate(history):
            db.insert("audit_events", {
                "ts": f"{day}T10:00:00Z", "actor": "user",
                "action": "app.add" if index == 0 else "app.update",
                "target": f"application:{app}", "approval": "user", "result": "ok",
                "details_json": json.dumps({"application_id": app, "to": reached}),
            })
    db.insert("assessments", {"job_id": 2, "fit_score": 45.0, "fit_band": 2.8, "confidence": 0.7})
    db.insert("candidate_facts", {"key": "experience.total_months", "value_json": "36",
                                  "provenance": "user_confirmed"})
    db.insert("interviews", {"application_id": 1, "stage": "Technical round",
                             "scheduled_at": "2026-03-12T10:00:00Z"})
    return initialised


def test_stats_numbers(dataset, cli):
    result = cli("app", "stats", "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert (data["total"], data["sent"], data["responses"]) == (6, 5, 3)
    assert data["funnel"] == {"to_apply": 1, "applied": 1, "viewed": 1, "shortlisted": 0,
                              "interview": 1, "offer": 1, "rejected": 1, "withdrawn": 0}
    assert data["response_rate"] == 0.6
    assert data["median_days_to_response"] == 2.0  # gaps 4, 2 and 2 days
    assert (data["weeks"], data["qualified_interviews"], data["interviews_per_week"]) == (2.0, 2, 1.0)
    assert data["reached"] == {"sent": 5, "responded": 3, "interview": 2, "offer": 1}
    assert data["by_channel"] == {
        "linkedin": {"sent": 2, "responses": 0, "interviews": 0, "response_rate": 0.0},
        "naukri": {"sent": 2, "responses": 2, "interviews": 1, "response_rate": 1.0},
        "referral": {"sent": 1, "responses": 1, "interviews": 1, "response_rate": 1.0},
    }


def test_stats_since_and_text(dataset, cli):
    data = cli("app", "stats", "--since", "2026-03-09", "--json").json["data"]
    assert (data["total"], data["sent"], data["responses"]) == (3, 2, 1)
    assert data["qualified_interviews"] == 1  # Acme's interview (10 March) predates its cohort
    text = cli("app", "stats").out
    assert "Response rate: 60% (3 of 5)" in text and "Naukri: 2 sent" in text


def test_stats_empty(initialised, cli):
    data = cli("app", "stats", "--json").json["data"]
    assert data["total"] == 0 and data["response_rate"] is None and data["median_days_to_response"] is None


def test_weekly_report(dataset, cli):
    result = cli("report", "weekly", "--week", "2026-W11", "--json")
    assert result.code == 0, result.out
    payload = result.json["data"]
    path = dataset.workspace / "reports" / "weekly-2026-W11.md"
    assert payload["path"] == str(path) and path.exists()
    data = payload["report"]
    assert (data["start"], data["end"], data["sent"]) == ("2026-03-09", "2026-03-15", 2)
    assert data["by_channel"] == {"linkedin": 1, "referral": 1}
    assert data["by_status"] == {"viewed": 1, "offer": 1}
    assert data["response_rate"] == {"this_week": 0.5, "previous_week": 0.667, "change": -0.167}
    assert data["north_star"]["this_week"] == 2 and data["north_star"]["previous_week"] == 0
    assert [item["company"] for item in data["follow_ups_due"]] == ["Vandelay Imports"]
    assert [item["stage"] for item in data["interviews_scheduled"]] == ["Technical round"]
    rejection = data["rejections_recent"][0]
    assert rejection["company"] == "Globex Labs" and rejection["fit_band"] == 2.8
    assert rejection["seniority_gap_years"] == 2.0
    assert data["prompts"][-1].startswith("Pick one experiment")

    text = path.read_text(encoding="utf-8")
    for expected in (
        "# JobPilot weekly review 2026-W11",
        "## North star: qualified interviews",
        "- This week: 2 (previous week: 0)",
        "- Total: 2",
        "- Referral: 1",
        "- This week's applications: 50%",
        "- Previous week's applications: 67%",
        "- Change: -17 points",
        "Vandelay Imports - Web Developer (Viewed, due 2026-03-14)",
        "2026-03-12T10:00:00Z: Acme Widgets - Frontend Engineer (Technical round)",
        "Globex Labs - Senior React Developer via Naukri; fit band 2.8; seniority gap 2.0 yrs",
        "## What to change",
    ):
        assert expected in text, expected
    assert db.query("SELECT target FROM audit_events WHERE action = 'report.weekly'")[0]["target"] == str(path)


def test_weekly_defaults_to_current_week_and_rejects_bad_week(dataset, cli):
    data = cli("report", "weekly", "--json").json["data"]["report"]
    assert data["week"] == "2026-W11"
    assert cli("report", "weekly", "--week", "2026-W60").code == 2
    assert cli("report", "weekly", "--week", "March").code == 2


def test_weekly_empty_week_prompts(dataset, cli):
    data = cli("report", "weekly", "--week", "2026-W01", "--json").json["data"]["report"]
    assert data["sent"] == 0 and data["response_rate"]["change"] is None
    assert any("No applications went out" in prompt for prompt in data["prompts"])
    assert any("No qualified interviews" in prompt for prompt in data["prompts"])
