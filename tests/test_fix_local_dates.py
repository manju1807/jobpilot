"""M6: stats and the weekly report compare local dates, not UTC date prefixes."""

from __future__ import annotations

import functools
import json
from datetime import date, timedelta, timezone

import pytest

from jobpilot import db
from jobpilot.tracker import analytics, dates, weekly

IST = timezone(timedelta(hours=5, minutes=30))
PST = timezone(timedelta(hours=-8))


@pytest.mark.parametrize("stamp, zone, day", [
    ("2026-03-15T20:00:00Z", IST, "2026-03-16"),  # 01:30 next morning in India
    ("2026-03-15T05:00:00Z", PST, "2026-03-14"),  # 21:00 the evening before in California
    ("2026-03-15T10:00:00+00:00", IST, "2026-03-15"),
    ("2026-03-15T10:00:00", IST, "2026-03-15"),   # no zone: read as UTC
    ("2026-03-15", IST, "2026-03-15"),
    (None, IST, None),
])
def test_local_date(stamp, zone, day):
    assert dates.local_date(stamp, zone) == day


@pytest.fixture
def in_india(monkeypatch):
    monkeypatch.setattr(dates, "local_date", functools.partial(dates.local_date, zone=IST))
    monkeypatch.setattr(dates, "today", lambda: date(2026, 3, 22))


def _application_with_late_interview(stamp: str) -> int:
    now = "2026-03-01T09:00:00Z"
    job = db.insert("jobs", {"company": "Acme", "title": "Engineer", "source": "naukri", "status": "applied",
                             "first_seen": now, "last_seen": now})
    app = db.insert("applications", {"job_id": job, "channel": "naukri", "status": "interview",
                                     "date_applied": "2026-03-10"})
    db.insert("audit_events", {"ts": stamp, "actor": "user", "action": "app.update",
                               "target": f"application:{app}", "approval": "user", "result": "ok",
                               "details_json": json.dumps({"application_id": app, "to": "interview"})})
    return app


def test_status_history_uses_the_local_day(initialised, in_india):
    app = _application_with_late_interview("2026-03-15T20:00:00Z")  # Monday 16 March in India
    conn = db.connect()
    try:
        assert analytics.status_history(conn)[app]["interview"] == "2026-03-16"
    finally:
        conn.close()


def test_weekly_counts_a_late_evening_utc_event_in_the_local_week(initialised, in_india):
    _application_with_late_interview("2026-03-15T20:00:00Z")  # Sunday in UTC, Monday in India
    conn = db.connect()
    try:
        w11 = weekly.weekly(conn, "2026-W11")
        w12 = weekly.weekly(conn, "2026-W12")
    finally:
        conn.close()
    assert w11["north_star"]["this_week"] == 0 and w12["north_star"]["this_week"] == 1


def test_weekly_interviews_scheduled_use_the_local_day(initialised, in_india):
    app = _application_with_late_interview("2026-03-12T09:00:00Z")
    db.insert("interviews", {"application_id": app, "stage": "Round 2", "scheduled_at": "2026-03-22T19:00:00Z"})
    conn = db.connect()
    try:
        w12 = weekly.weekly(conn, "2026-W12")
        w13 = weekly.weekly(conn, "2026-W13")
    finally:
        conn.close()
    assert w12["interviews_scheduled"] == []  # 00:30 on Monday 23 March in India
    assert [item["stage"] for item in w13["interviews_scheduled"]] == ["Round 2"]
