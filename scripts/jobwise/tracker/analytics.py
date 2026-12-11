"""Funnel statistics for `app stats` and the weekly report.

Status history comes from the audit trail: every `app.add` / `app.update` event
that changes the status carries ``to`` in its details, and the event's local date
(the UTC timestamp converted to the user's time zone) is when the status was reached. Rows imported from a spreadsheet have no history; for them an
Interview or Offer status is dated by the application date (an approximation).
"""

from __future__ import annotations

import sqlite3
import statistics
from collections import Counter
from datetime import date

from .. import db
from . import dates, layout
from .store import ACTION_ADD, ACTION_UPDATE

DAYS_PER_WEEK = 7


def status_history(conn: sqlite3.Connection) -> dict[int, dict[str, str]]:
    """{application_id: {status: first date it was reached (ISO)}}."""
    rows = db.query(
        "SELECT ts, details_json FROM audit_events WHERE action IN (?, ?) ORDER BY id",
        (ACTION_ADD, ACTION_UPDATE),
        conn=conn,
    )
    history: dict[int, dict[str, str]] = {}
    for row in rows:
        details = db.loads(row["details_json"], {}) or {}
        app_id, status = details.get("application_id"), details.get("to")
        if not isinstance(app_id, int) or status not in layout.STATUSES:
            continue
        history.setdefault(app_id, {}).setdefault(status, dates.local_date(row["ts"]))
    return history


def _first(reached: dict[str, str], statuses) -> str | None:
    found = [reached[status] for status in statuses if status in reached]
    return min(found) if found else None


def enrich(app: dict, reached: dict[str, str]) -> dict:
    """Add responded/interviewed flags and dates derived from the history."""
    status = app["status"]
    responded_on = _first(reached, layout.RESPONSE_STATUSES)
    interview_on = _first(reached, layout.INTERVIEW_STATUSES)
    if interview_on is None and status in layout.INTERVIEW_STATUSES:
        interview_on = app["date_applied"]
    rejected_on = reached.get("rejected") or (app["date_applied"] if status == "rejected" else None)
    return {
        **app,
        "sent": status != "to_apply",
        "responded": status in layout.RESPONSE_STATUSES or responded_on is not None,
        "responded_on": responded_on,
        "interviewed": status in layout.INTERVIEW_STATUSES or interview_on is not None,
        "interview_on": interview_on,
        "rejected_on": rejected_on,
    }


def load_applications(conn: sqlite3.Connection) -> list[dict]:
    """Every application with job details and derived history fields."""
    rows = db.query(
        "SELECT a.id, a.job_id, a.date_applied, a.channel, a.status, a.follow_up_date, "
        "a.created_at, j.company, j.title, j.exp_min, j.exp_max "
        "FROM applications a LEFT JOIN jobs j ON j.id = a.job_id ORDER BY a.id",
        conn=conn,
    )
    history = status_history(conn)
    return [enrich(row, history.get(row["id"], {})) for row in rows]


def rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def channel_breakdown(apps: list[dict]) -> dict[str, dict]:
    """Per-channel sent, responses, interviews and response rate (sent apps only)."""
    result: dict[str, dict] = {}
    for app in apps:
        if not app["sent"]:
            continue
        entry = result.setdefault(app["channel"] or "unknown", {"sent": 0, "responses": 0, "interviews": 0})
        entry["sent"] += 1
        entry["responses"] += int(app["responded"])
        entry["interviews"] += int(app["interviewed"])
    for entry in result.values():
        entry["response_rate"] = rate(entry["responses"], entry["sent"])
    return dict(sorted(result.items()))


def median_days_to_response(apps: list[dict]) -> float | None:
    gaps = []
    for app in apps:
        applied, responded = dates.to_date(app["date_applied"]), dates.to_date(app["responded_on"])
        if applied and responded and responded >= applied:
            gaps.append((responded - applied).days)
    return float(statistics.median(gaps)) if gaps else None


def _app_day(app: dict) -> str:
    return app["date_applied"] or dates.local_date(app["created_at"])


def stats(conn: sqlite3.Connection, since: str | None = None) -> dict:
    """Funnel by status and channel, response rate, interviews/week, median response time."""
    apps = [app for app in load_applications(conn) if since is None or _app_day(app) >= since]
    today = dates.today()
    sent = [app for app in apps if app["sent"]]
    responses = sum(app["responded"] for app in sent)
    start = dates.to_date(since) or min((dates.to_date(_app_day(a)) for a in apps), default=today)
    weeks = max(1.0, ((today - start).days + 1) / DAYS_PER_WEEK)
    interviews = [
        app for app in apps
        if app["interview_on"] and start <= dates.to_date(app["interview_on"]) <= today
    ]
    counts = Counter(app["status"] for app in apps)
    return {
        "since": since,
        "until": today.isoformat(),
        "total": len(apps),
        "sent": len(sent),
        "funnel": {status: counts.get(status, 0) for status in layout.STATUSES},
        "reached": {
            "sent": len(sent),
            "responded": responses,
            "interview": sum(app["interviewed"] for app in apps),
            "offer": counts.get("offer", 0),
        },
        "by_channel": channel_breakdown(apps),
        "responses": responses,
        "response_rate": rate(responses, len(sent)),
        "weeks": round(weeks, 2),
        "qualified_interviews": len(interviews),
        "interviews_per_week": round(len(interviews) / weeks, 2),
        "median_days_to_response": median_days_to_response(sent),
    }


def in_range(iso: str | None, start: date, end: date) -> bool:
    day = dates.to_date(iso)
    return day is not None and start <= day <= end


def stats_text(data: dict) -> str:
    """Human summary for `app stats`."""
    rate_text = "-" if data["response_rate"] is None else f"{data['response_rate']:.0%}"
    median = data["median_days_to_response"]
    lines = [
        f"Applications: {data['total']} tracked, {data['sent']} sent"
        + (f" since {data['since']}" if data["since"] else ""),
        "Funnel: " + ", ".join(
            f"{layout.STATUS_LABELS[s]} {n}" for s, n in data["funnel"].items() if n
        ) if data["total"] else "Funnel: (no applications)",
        f"Response rate: {rate_text} ({data['responses']} of {data['sent']})",
        f"Qualified interviews: {data['qualified_interviews']} "
        f"({data['interviews_per_week']} per week over {data['weeks']} weeks)",
        f"Median days to response: {'-' if median is None else f'{median:g}'}",
    ]
    for channel, entry in data["by_channel"].items():
        channel_rate = "-" if entry["response_rate"] is None else f"{entry['response_rate']:.0%}"
        lines.append(
            f"  {layout.channel_label(channel)}: {entry['sent']} sent, "
            f"{entry['responses']} responses ({channel_rate}), {entry['interviews']} interviews"
        )
    return "\n".join(lines)
