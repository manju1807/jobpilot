"""Weekly review data and its Markdown rendering (`report weekly`).

North-star metric: qualified interviews per week, meaning applications that
reached Interview (or a later stage) during the week.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, timedelta

from .. import db
from . import analytics, dates, layout

REJECTION_LOOKBACK_DAYS = 28
LOW_RESPONSE_RATE = 0.1
MIN_SENT_FOR_RATE = 5
MONTHS_PER_YEAR = 12


def _cohort(apps: list[dict], start: date, end: date) -> list[dict]:
    return [app for app in apps if app["sent"] and analytics.in_range(app["date_applied"], start, end)]


def _week_numbers(apps: list[dict], start: date, end: date) -> dict:
    cohort = _cohort(apps, start, end)
    responded = sum(app["responded"] for app in cohort)
    return {
        "sent": len(cohort),
        "responded": responded,
        "response_rate": analytics.rate(responded, len(cohort)),
        "qualified_interviews": sum(
            analytics.in_range(app["interview_on"], start, end) for app in apps
        ),
        "responses_received": sum(
            analytics.in_range(app["responded_on"], start, end) for app in apps
        ),
    }


def _candidate_years(conn: sqlite3.Connection) -> float | None:
    rows = db.query(
        "SELECT value_json FROM candidate_facts WHERE key = 'experience.total_months'", conn=conn
    )
    value = db.loads(rows[0]["value_json"]) if rows else None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(value / MONTHS_PER_YEAR, 1)
    return None


def _latest_bands(conn: sqlite3.Connection) -> dict[int, float]:
    rows = db.query(
        "SELECT job_id, fit_band FROM assessments WHERE id IN "
        "(SELECT MAX(id) FROM assessments GROUP BY job_id)",
        conn=conn,
    )
    return {row["job_id"]: row["fit_band"] for row in rows if row["fit_band"] is not None}


def _rejections(conn: sqlite3.Connection, apps: list[dict], end: date) -> list[dict]:
    """Rejections in the last four weeks, with channel, fit band and seniority gap."""
    start = end - timedelta(days=REJECTION_LOOKBACK_DAYS - 1)
    bands, years = _latest_bands(conn), _candidate_years(conn)
    found = []
    for app in apps:
        if app["status"] != "rejected" or not analytics.in_range(app["rejected_on"], start, end):
            continue
        gap = None
        if years is not None and app["exp_min"] is not None:
            gap = round(float(app["exp_min"]) - years, 1)
        found.append({
            "id": app["id"], "company": app["company"], "title": app["title"],
            "channel": app["channel"], "rejected_on": app["rejected_on"],
            "fit_band": bands.get(app["job_id"]), "exp_asked": layout.format_exp(app["exp_min"], app["exp_max"]),
            "seniority_gap_years": gap,
        })
    return found


def _interviews_scheduled(conn: sqlite3.Connection, start: date, end: date) -> list[dict]:
    """Interviews whose local date (scheduled_at is stored in UTC) falls in the week."""
    rows = db.query(
        "SELECT i.id, i.application_id, i.stage, i.scheduled_at, j.company, j.title "
        "FROM interviews i LEFT JOIN applications a ON a.id = i.application_id "
        "LEFT JOIN jobs j ON j.id = a.job_id "
        "WHERE i.scheduled_at IS NOT NULL ORDER BY i.scheduled_at",
        conn=conn,
    )
    return [row for row in rows if analytics.in_range(dates.local_date(row["scheduled_at"]), start, end)]


def _follow_ups_due(apps: list[dict], as_of: date) -> list[dict]:
    return [
        {"id": app["id"], "company": app["company"], "title": app["title"],
         "channel": app["channel"], "status": app["status"], "follow_up_date": app["follow_up_date"]}
        for app in apps
        if app["status"] in layout.FOLLOW_UP_STATUSES
        and app["follow_up_date"] and dates.to_date(app["follow_up_date"]) <= as_of
    ]


def weekly(conn: sqlite3.Connection, week: str | None = None) -> dict:
    """Collect the weekly review numbers for ISO week ``week`` (default: this week)."""
    label, start, end = dates.parse_week(week)
    apps = analytics.load_applications(conn)
    cohort = _cohort(apps, start, end)
    this_week = _week_numbers(apps, start, end)
    previous = _week_numbers(apps, start - timedelta(days=7), end - timedelta(days=7))
    as_of = min(end, dates.today())
    data = {
        "week": label,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "sent": this_week["sent"],
        "by_channel": dict(sorted(Counter(app["channel"] or "unknown" for app in cohort).items())),
        "by_status": {
            status: count
            for status in layout.STATUSES
            if (count := sum(app["status"] == status for app in cohort))
        },
        "follow_ups_due": _follow_ups_due(apps, as_of),
        "follow_ups_as_of": as_of.isoformat(),
        "interviews_scheduled": _interviews_scheduled(conn, start, end),
        "response_rate": _change(this_week["response_rate"], previous["response_rate"]),
        "responses_received": this_week["responses_received"],
        "north_star": {
            "metric": "qualified interviews per week",
            "this_week": this_week["qualified_interviews"],
            "previous_week": previous["qualified_interviews"],
        },
        "previous_week": previous,
        "rejections_recent": _rejections(conn, apps, end),
    }
    data["prompts"] = prompts(data)
    return data


def _change(current: float | None, before: float | None) -> dict:
    delta = None if current is None or before is None else round(current - before, 3)
    return {"this_week": current, "previous_week": before, "change": delta}


def prompts(data: dict) -> list[str]:
    """Questions for the "what to change" section, from simple rules."""
    found = []
    rate = data["response_rate"]["this_week"]
    if data["sent"] == 0:
        found.append("No applications went out this week. What blocked you, and what is a realistic target for next week?")
    elif rate is not None and data["sent"] >= MIN_SENT_FOR_RATE and rate < LOW_RESPONSE_RATE:
        found.append("Response rate is under 10%. Are you targeting roles inside your fit band, and is the resume tailored to each JD?")
    if data["follow_ups_due"]:
        found.append(f"{len(data['follow_ups_due'])} follow-ups are due. Which of them deserve a short, polite nudge this week?")
    if data["north_star"]["this_week"] == 0:
        found.append("No qualified interviews this week. Which single change (channel, role level, resume version or referrals) will you test next week?")
    if len(data["by_channel"]) == 1 and data["sent"] >= MIN_SENT_FOR_RATE:
        found.append("Every application used one channel. Would a referral or a direct company-site application add signal?")
    if data["rejections_recent"]:
        found.append("Look at the recent rejections: do they share a channel, a seniority gap or a low fit band?")
    found.append("Pick one experiment for next week: change one variable and keep the rest the same.")
    return found


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def render_markdown(data: dict) -> str:
    """The weekly report file contents."""
    rate, star = data["response_rate"], data["north_star"]
    lines = [
        f"# JobPilot weekly review {data['week']}",
        "",
        f"Week: {data['start']} to {data['end']}",
        "",
        "## North star: qualified interviews",
        "",
        f"- This week: {star['this_week']} (previous week: {star['previous_week']})",
        "",
        "## Applications sent",
        "",
        f"- Total: {data['sent']}",
    ]
    lines += [f"- {layout.channel_label(ch) or ch}: {n}" for ch, n in data["by_channel"].items()]
    lines += ["", "By current status:", ""]
    lines += [f"- {layout.STATUS_LABELS[s]}: {n}" for s, n in data["by_status"].items()] or ["- (none)"]
    change = rate["change"]
    lines += [
        "", "## Response rate", "",
        f"- This week's applications: {_pct(rate['this_week'])}",
        f"- Previous week's applications: {_pct(rate['previous_week'])}",
        f"- Change: {'-' if change is None else f'{change * 100:+.0f} points'}",
        f"- Responses received this week: {data['responses_received']}",
    ]
    lines += _render_lists(data)
    lines += ["", "## What to change", ""] + [f"- {text}" for text in data["prompts"]]
    return "\n".join(lines) + "\n"


def _render_lists(data: dict) -> list[str]:
    lines = ["", f"## Follow-ups due (as of {data['follow_ups_as_of']})", ""]
    lines += [
        f"- #{item['id']} {item['company'] or '?'} - {item['title'] or '?'} "
        f"({layout.STATUS_LABELS[item['status']]}, due {item['follow_up_date']})"
        for item in data["follow_ups_due"]
    ] or ["- None"]
    lines += ["", "## Interviews scheduled", ""]
    lines += [
        f"- {item['scheduled_at']}: {item['company'] or '?'} - {item['title'] or '?'}"
        + (f" ({item['stage']})" if item["stage"] else "")
        for item in data["interviews_scheduled"]
    ] or ["- None"]
    lines += ["", "## Recent rejections (last 4 weeks)", ""]
    lines += [
        f"- {item['company'] or '?'} - {item['title'] or '?'} via "
        f"{layout.channel_label(item['channel']) or '?'}; fit band {item['fit_band'] or '-'}; "
        f"seniority gap {'-' if item['seniority_gap_years'] is None else item['seniority_gap_years']} yrs"
        for item in data["rejections_recent"]
    ] or ["- None"]
    return lines
