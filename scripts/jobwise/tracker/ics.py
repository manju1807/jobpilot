"""iCalendar (RFC 5545) export of follow-up reminders and interviews.

`fetch_events(conn, now)` reads what goes into the calendar; everything else is a
pure function of rows. Follow-ups become all-day events on the follow-up date for
applications whose status still needs a nudge (`layout.FOLLOW_UP_STATUSES`).
Interviews become one-hour events in UTC. Events carry only the stage, job title and
company: interview notes and feedback stay out of the file because calendars are
often synced to third-party services.

Company names, titles and stages are user (or job-board) text, so TEXT values are
escaped, control characters are collapsed to a space and every content line is
folded at 75 octets.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from .. import db
from ..output import ValidationError
from . import layout

CRLF = "\r\n"
FOLD_LIMIT_OCTETS = 75
FOLD_PREFIX = " "
PRODID = "-//Jobwise//Jobwise CLI//EN"
CALENDAR_NAME = "Jobwise"
UID_DOMAIN = "jobwise.local"
INTERVIEW_DURATION = timedelta(hours=1)
UNKNOWN = "?"
UTC_FORMAT = "%Y%m%dT%H%M%SZ"
DATE_FORMAT = "%Y%m%d"

_NEWLINES_RE = re.compile(r"\r\n|\r|[  \x85]")
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]+")
_TEXT_ESCAPES = (("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\n", "\\n"))

_FOLLOW_UP_SQL = """
SELECT a.id, a.follow_up_date, j.company, j.title
FROM applications a LEFT JOIN jobs j ON j.id = a.job_id
WHERE a.follow_up_date IS NOT NULL AND a.status IN ({marks})
ORDER BY a.follow_up_date, a.id
"""
_INTERVIEW_SQL = """
SELECT i.id, i.stage, i.scheduled_at, j.company, j.title
FROM interviews i
LEFT JOIN applications a ON a.id = i.application_id
LEFT JOIN jobs j ON j.id = a.job_id
WHERE i.scheduled_at IS NOT NULL AND i.scheduled_at >= ?
ORDER BY i.scheduled_at, i.id
"""


# --------------------------------------------------------------------------- data


def fetch_events(conn: sqlite3.Connection, now: datetime) -> tuple[list[dict], list[dict]]:
    """Return (follow-ups, interviews) to export.

    Interviews count as upcoming until their one-hour slot has ended, so one in
    progress at export time is still included.
    """
    marks = ", ".join("?" for _ in layout.FOLLOW_UP_STATUSES)
    follow_ups = db.query(_FOLLOW_UP_SQL.format(marks=marks), layout.FOLLOW_UP_STATUSES, conn=conn)
    interviews = db.query(_INTERVIEW_SQL, (_iso_utc(now - INTERVIEW_DURATION),), conn=conn)
    return follow_ups, interviews


def _iso_utc(moment: datetime) -> str:
    utc = moment.astimezone(timezone.utc).replace(microsecond=0)
    return utc.isoformat().replace("+00:00", "Z")


# --------------------------------------------------------------------------- text


def clean_text(value: object) -> str:
    """Normalise line breaks to \\n, collapse other control characters, strip."""
    text = _NEWLINES_RE.sub("\n", "" if value is None else str(value))
    return _CONTROL_RE.sub(" ", text).strip()


def escape_text(value: object) -> str:
    """Escape a TEXT property value (RFC 5545 section 3.3.11)."""
    escaped = clean_text(value)
    for raw, replacement in _TEXT_ESCAPES:
        escaped = escaped.replace(raw, replacement)
    return escaped


def fold_line(line: str) -> str:
    """Fold a content line so no physical line exceeds 75 octets of UTF-8.

    Continuation lines start with one space; multi-byte characters are never split.
    """
    pieces, current, size = [], [], 0
    for char in line:
        width = len(char.encode("utf-8"))
        limit = FOLD_LIMIT_OCTETS - (len(FOLD_PREFIX) if pieces else 0)
        if size + width > limit:
            pieces.append("".join(current))
            current, size = [], 0
        current.append(char)
        size += width
    pieces.append("".join(current))
    return (CRLF + FOLD_PREFIX).join(pieces)


def format_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime(UTC_FORMAT)


def parse_utc(text: str) -> datetime:
    """Parse stored ISO-8601 text such as 2026-12-12T10:00:00Z as an aware datetime."""
    value = text.strip()
    if value.endswith(("Z", "z")):
        value = value[:-1] + "+00:00"
    moment = datetime.fromisoformat(value)
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def _job_label(row: dict) -> str:
    title = clean_text(row.get("title")) or UNKNOWN
    company = clean_text(row.get("company")) or UNKNOWN
    return f"{title} at {company}"


# --------------------------------------------------------------------------- events


def _parse_date(text: str, row_id: object) -> date:
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError as exc:
        raise ValidationError(f"application {row_id} has an invalid follow-up date: {text!r}") from exc


def follow_up_event(row: dict, stamp: str) -> list[str]:
    """Content lines (unfolded) for one all-day follow-up reminder."""
    day = _parse_date(str(row["follow_up_date"]), row["id"])
    return [
        "BEGIN:VEVENT",
        f"UID:jobwise-followup-{int(row['id'])}@{UID_DOMAIN}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{day.strftime(DATE_FORMAT)}",
        f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime(DATE_FORMAT)}",
        f"SUMMARY:{escape_text('Follow up: ' + _job_label(row))}",
        "TRANSP:TRANSPARENT",
        "END:VEVENT",
    ]


def interview_event(row: dict, stamp: str) -> list[str]:
    """Content lines (unfolded) for one one-hour interview."""
    try:
        start = parse_utc(str(row["scheduled_at"]))
    except ValueError as exc:
        raise ValidationError(
            f"interview {row['id']} has an invalid time: {row['scheduled_at']!r}") from exc
    stage = clean_text(row.get("stage")) or UNKNOWN
    return [
        "BEGIN:VEVENT",
        f"UID:jobwise-interview-{int(row['id'])}@{UID_DOMAIN}",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{format_utc(start)}",
        f"DTEND:{format_utc(start + INTERVIEW_DURATION)}",
        f"SUMMARY:{escape_text(f'Interview ({stage}): ' + _job_label(row))}",
        "END:VEVENT",
    ]


def build_calendar(follow_ups: Iterable[dict], interviews: Iterable[dict], now: datetime) -> str:
    """Return the whole VCALENDAR as text with CRLF line endings and folded lines."""
    stamp = format_utc(now)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{CALENDAR_NAME}",
    ]
    for row in follow_ups:
        lines.extend(follow_up_event(row, stamp))
    for row in interviews:
        lines.extend(interview_event(row, stamp))
    lines.append("END:VCALENDAR")
    return "".join(fold_line(line) + CRLF for line in lines)
