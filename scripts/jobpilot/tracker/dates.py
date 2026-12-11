"""Date helpers for the tracker: today, parsing user dates and ISO weeks.

`today()` is the single source of "now" for the tracker, so tests can replace it.
Stored dates are ISO `YYYY-MM-DD` text.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone, tzinfo

from ..output import ValidationError

FOLLOW_UP_DAYS = 7
_WEEK_RE = re.compile(r"^(\d{4})-?W(\d{1,2})$", re.IGNORECASE)

# Formats accepted from spreadsheets and CSV files. Slash and dash dates are read
# day-first (the India module is the first regional module); ISO is preferred.
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%y",
    "%d/%m/%y",
)


def today() -> date:
    """Today's local date."""
    return date.today()


def parse_date(value, *, field: str = "date") -> str | None:
    """Return ISO `YYYY-MM-DD` for a date-like value, None for blanks.

    Raises ValidationError for text that is not a recognised date.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    if "T" in text and len(text) > 10:
        text = text.split("T", 1)[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValidationError(f"{field}: not a date: {text!r} (use YYYY-MM-DD)")


def local_date(stamp: str | None, zone: tzinfo | None = None) -> str | None:
    """The local calendar date (ISO) of a stored timestamp.

    Timestamps are stored in UTC ("2026-03-15T20:30:00Z"); a status reached at 23:30
    in India is 18:00Z, and late-evening UTC times belong to the next local day. A plain
    date stays as it is; a time without a zone is read as UTC. ``zone`` defaults to the
    computer's local time zone.
    """
    if not stamp:
        return None
    text = str(stamp).strip()
    if len(text) <= len("YYYY-MM-DD"):
        return text
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return text[:10]
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(zone).date().isoformat()


def to_date(iso: str | None) -> date | None:
    """Turn stored ISO text into a date (None stays None)."""
    if not iso:
        return None
    return date.fromisoformat(str(iso)[:10])


def add_days(iso: str, days: int) -> str:
    return (date.fromisoformat(iso) + timedelta(days=days)).isoformat()


def iso_week_label(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def parse_week(label: str | None) -> tuple[str, date, date]:
    """Return (label, monday, sunday) for `YYYY-Www`, or the current week for None."""
    if label is None:
        monday = today() - timedelta(days=today().isoweekday() - 1)
        return iso_week_label(monday), monday, monday + timedelta(days=6)
    match = _WEEK_RE.match(label.strip())
    if not match:
        raise ValidationError(f"--week must look like 2026-W07, got {label!r}")
    try:
        monday = date.fromisocalendar(int(match.group(1)), int(match.group(2)), 1)
    except ValueError as exc:
        raise ValidationError(f"--week {label!r} is not a valid ISO week: {exc}") from exc
    return iso_week_label(monday), monday, monday + timedelta(days=6)
