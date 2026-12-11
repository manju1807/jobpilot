"""`app add|update|list` behaviour (package D)."""

from __future__ import annotations

from datetime import date

import pytest

from jobpilot import db
from jobpilot.tracker import dates, store

TODAY = date(2026, 3, 15)


@pytest.fixture
def today(monkeypatch):
    monkeypatch.setattr(dates, "today", lambda: TODAY)
    return TODAY


def make_job(**values) -> int:
    now = db.utc_now()
    row = {"source": "naukri", "company": "Acme Widgets", "title": "Frontend Engineer",
           "status": "new", "first_seen": now, "last_seen": now, **values}
    return db.insert("jobs", row)


def test_add_defaults_status_date_follow_up_and_job_status(initialised, cli, today):
    job = make_job()
    result = cli("app", "add", "--job", job, "--channel", "naukri", "--json")
    assert result.code == 0, result.out
    app = result.json["data"]["application"]
    assert app["status"] == "applied"
    assert app["date_applied"] == "2026-03-15"
    assert app["follow_up_date"] == "2026-03-22"
    assert db.get("jobs", job)["status"] == "applied"
    events = db.query("SELECT * FROM audit_events WHERE action = 'app.add'")
    assert len(events) == 1 and events[0]["target"] == f"application:{app['id']}"


def test_add_with_explicit_values(initialised, cli, today):
    job = make_job()
    result = cli("app", "add", "--job", job, "--channel", "referral", "--date", "2026-03-01",
                 "--follow-up", "2026-03-04", "--notes", "Referred by a friend", "--json")
    app = result.json["data"]["application"]
    assert (app["date_applied"], app["follow_up_date"], app["notes"]) == (
        "2026-03-01", "2026-03-04", "Referred by a friend")


def test_add_to_apply_has_no_date_and_shortlists_job(initialised, cli, today):
    job = make_job()
    app = cli("app", "add", "--job", job, "--channel", "linkedin", "--status", "To apply",
              "--json").json["data"]["application"]
    assert app["status"] == "to_apply" and app["date_applied"] is None and app["follow_up_date"] is None
    assert db.get("jobs", job)["status"] == "shortlisted"


def test_add_refuses_duplicate_active_application(initialised, cli, today):
    job = make_job()
    assert cli("app", "add", "--job", job, "--channel", "naukri").code == 0
    duplicate = cli("app", "add", "--job", job, "--channel", "naukri", "--json")
    assert duplicate.code == 2 and duplicate.json["data"]["existing_id"] == 1
    cli("app", "update", "1", "--status", "rejected")
    assert cli("app", "add", "--job", job, "--channel", "email").code == 0


def test_add_unknown_job_and_bad_input(initialised, cli, today):
    assert cli("app", "add", "--job", "99", "--channel", "naukri").code == 2
    job = make_job()
    assert cli("app", "add", "--job", job, "--channel", "fax").code == 1
    assert cli("app", "add", "--job", job, "--channel", "naukri", "--date", "someday").code == 1
    assert cli("app", "add", "--job", job, "--channel", "naukri", "--status", "ghosted").code == 1
    assert cli("app", "add", "--job", job, "--channel", "naukri", "--resume", "5").code == 2


def test_add_enforces_fit_gate_unless_override(initialised, cli, today):
    job = make_job()
    db.insert("assessments", {"job_id": job, "fit_score": 40, "fit_band": 2.6, "confidence": 0.8})
    blocked = cli("app", "add", "--job", job, "--channel", "naukri", "--json")
    assert blocked.code == 2 and "fit threshold" in blocked.json["error"]
    allowed = cli("app", "add", "--job", job, "--channel", "naukri",
                  "--override-reason", "Hiring manager asked me to apply", "--json")
    assert allowed.code == 0
    data = allowed.json["data"]
    assert data["application"]["override_reason"] == "Hiring manager asked me to apply"
    assert data["fit"]["below_threshold"] is True


def test_update_status_notes_and_follow_up(initialised, cli, today):
    job = make_job()
    cli("app", "add", "--job", job, "--channel", "naukri")
    result = cli("app", "update", "1", "--status", "interview", "--notes", "Round 1 on Monday",
                 "--follow-up", "2026-03-20", "--json")
    assert result.code == 0
    data = result.json["data"]
    assert data["warnings"] == []
    app = data["application"]
    assert (app["status"], app["notes"], app["follow_up_date"]) == ("interview", "Round 1 on Monday", "2026-03-20")
    event = db.query("SELECT details_json FROM audit_events WHERE action = 'app.update'")[0]
    details = db.loads(event["details_json"])
    assert details["from"] == "applied" and details["to"] == "interview"


def test_update_warns_on_odd_transition_but_saves(initialised, cli, today):
    job = make_job()
    cli("app", "add", "--job", job, "--channel", "naukri")
    cli("app", "update", "1", "--status", "rejected")
    result = cli("app", "update", "1", "--status", "offer", "--json")
    assert result.code == 0
    assert result.json["data"]["application"]["status"] == "offer"
    assert "unusual status change Rejected -> Offer" in result.json["data"]["warnings"][0]
    human = cli("app", "update", "1", "--status", "offer")
    assert "warning: status is already Offer" in human.out


def test_update_from_to_apply_fills_dates(initialised, cli, today):
    job = make_job()
    db.insert("assessments", {"job_id": job, "fit_score": 85, "fit_band": 4.4, "confidence": 0.9})
    cli("app", "add", "--job", job, "--channel", "naukri", "--status", "to_apply")
    app = cli("app", "update", "1", "--status", "applied", "--json").json["data"]["application"]
    assert (app["date_applied"], app["follow_up_date"]) == ("2026-03-15", "2026-03-22")
    assert db.get("jobs", job)["status"] == "applied"


def test_update_errors(initialised, cli, today):
    assert cli("app", "update", "1").code == 1
    assert cli("app", "update", "7", "--status", "viewed").code == 2


def test_list_filters_and_due(initialised, cli, today):
    first, second, third = make_job(), make_job(title="UI Engineer"), make_job(title="Web Developer")
    cli("app", "add", "--job", first, "--channel", "naukri", "--date", "2026-03-01")
    cli("app", "add", "--job", second, "--channel", "linkedin", "--date", "2026-03-10")
    cli("app", "add", "--job", third, "--channel", "email", "--date", "2026-03-02")
    cli("app", "update", "3", "--status", "rejected")
    everything = cli("app", "list", "--json").json["data"]
    assert [app["id"] for app in everything] == [1, 3, 2]
    assert [a["id"] for a in cli("app", "list", "--status", "rejected", "--json").json["data"]] == [3]
    due = cli("app", "list", "--due", "--json").json["data"]
    assert [app["id"] for app in due] == [1]  # follow-up 2026-03-08; #2 is due 03-17, #3 closed
    assert "Acme Widgets" in cli("app", "list", "--due").out
    cli("app", "update", "1", "--status", "viewed")
    assert len(cli("app", "list", "--due", "--json").json["data"]) == 1
    cli("app", "update", "1", "--status", "shortlisted")
    assert cli("app", "list", "--due").out.strip() == "No follow-ups due."


def test_transition_table():
    assert store.transition_warning("applied", "viewed") is None
    assert store.transition_warning("interview", "interview") is None
    assert "already" in store.transition_warning("applied", "applied")
    assert "unusual" in store.transition_warning("withdrawn", "applied")


def test_requires_init(jp_env, cli):
    assert cli("app", "list").code == 4


# ------------------------------------------------------------ fit gate on update (H2)


def _to_apply(cli, job: int) -> None:
    assert cli("app", "add", "--job", job, "--channel", "naukri", "--status", "to_apply").code == 0


@pytest.mark.parametrize("status", ["applied", "viewed", "shortlisted", "interview", "offer", "rejected"])
def test_update_to_applied_like_runs_the_fit_gate(initialised, cli, today, status):
    job = make_job()
    db.insert("assessments", {"job_id": job, "fit_score": 40, "fit_band": 2.6, "confidence": 0.8})
    _to_apply(cli, job)
    blocked = cli("app", "update", "1", "--status", status, "--json")
    assert blocked.code == 2 and "fit threshold" in blocked.json["error"]
    assert db.get("applications", 1)["status"] == "to_apply"
    assert db.get("jobs", job)["status"] == "shortlisted"


def test_update_without_assessment_needs_an_override_reason(initialised, cli, today):
    job = make_job()
    _to_apply(cli, job)
    blocked = cli("app", "update", "1", "--status", "applied", "--json")
    assert blocked.code == 2
    assert "no fit assessment" in blocked.json["error"] and "--override-reason" in blocked.json["error"]
    allowed = cli("app", "update", "1", "--status", "applied", "--override-reason",
                  "Referral from a former manager", "--json")
    assert allowed.code == 0, allowed.out
    app = allowed.json["data"]["application"]
    assert (app["status"], app["override_reason"]) == ("applied", "Referral from a former manager")
    details = db.loads(db.query("SELECT details_json FROM audit_events WHERE action = 'app.update' "
                                "ORDER BY id DESC LIMIT 1")[0]["details_json"])
    assert details["override_reason"] == "Referral from a former manager"


def test_update_below_threshold_with_override_passes(initialised, cli, today):
    job = make_job()
    db.insert("assessments", {"job_id": job, "fit_score": 40, "fit_band": 2.6, "confidence": 0.8})
    _to_apply(cli, job)
    result = cli("app", "update", "1", "--status", "applied", "--override-reason", "Dream company", "--json")
    assert result.code == 0 and result.json["data"]["fit"]["below_threshold"] is True


def test_stored_override_reason_counts_for_the_update(initialised, cli, today):
    job = make_job()
    cli("app", "add", "--job", job, "--channel", "naukri", "--status", "to_apply",
        "--override-reason", "Recruiter reached out")
    assert cli("app", "update", "1", "--status", "applied").code == 0


def test_withdrawing_a_to_apply_entry_needs_no_gate(initialised, cli, today):
    job = make_job()
    _to_apply(cli, job)
    assert cli("app", "update", "1", "--status", "withdrawn").code == 0


def test_blank_override_reason_does_not_pass(initialised, cli, today):
    job = make_job()
    _to_apply(cli, job)
    assert cli("app", "update", "1", "--status", "applied", "--override-reason", "   ").code == 2


# ------------------------------------------------------ notes-only update logging (M7)


def test_notes_only_update_logs_no_status(initialised, cli, today):
    job = make_job()
    cli("app", "add", "--job", job, "--channel", "naukri")
    assert cli("app", "update", "1", "--notes", "Called the recruiter").code == 0
    details = db.loads(db.query("SELECT details_json FROM audit_events WHERE action = 'app.update'")[0]
                       ["details_json"])
    assert "to" not in details and "from" not in details and details["fields"] == ["notes"]


def test_notes_update_does_not_date_an_imported_status(initialised, cli, today):
    from jobpilot.tracker import analytics

    job = make_job()
    db.insert("applications", {"job_id": job, "channel": "naukri", "status": "interview",
                               "date_applied": "2026-02-01"})
    cli("app", "update", "1", "--notes", "still waiting")
    conn = db.connect()
    try:
        assert analytics.status_history(conn) == {}
    finally:
        conn.close()
