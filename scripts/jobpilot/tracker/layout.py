"""The tracker layout shared by xlsx and csv (architecture.md section 11).

A tracker row is a dict keyed by the `KEYS` below. Values are display values:
ISO date text, status labels ("To apply", "Applied", ...) and channel labels.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

# (key, header) in sheet order.
COLUMNS: tuple[tuple[str, str], ...] = (
    ("num", "#"),
    ("date_applied", "Date Applied"),
    ("company", "Company"),
    ("role", "Role"),
    ("exp_asked", "Exp Asked (yrs)"),
    ("location", "Location"),
    ("salary", "Salary"),
    ("apply_via", "Apply Via"),
    ("status", "Status"),
    ("follow_up_date", "Follow-up Date"),
    ("notes", "Response / Notes"),
    ("job_id", "Job ID"),
    ("link", "Link"),
)
KEYS = tuple(key for key, _ in COLUMNS)
HEADERS = tuple(header for _, header in COLUMNS)

STATUSES = (
    "to_apply",
    "applied",
    "viewed",
    "shortlisted",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
)
STATUS_LABELS = {
    "to_apply": "To apply",
    "applied": "Applied",
    "viewed": "Viewed",
    "shortlisted": "Shortlisted",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
}
LABEL_STATUSES = {label.lower(): status for status, label in STATUS_LABELS.items()}

# A "response" is a decision by the employer. Viewed is not a response.
RESPONSE_STATUSES = ("shortlisted", "interview", "offer", "rejected")
INTERVIEW_STATUSES = ("interview", "offer")
FOLLOW_UP_STATUSES = ("applied", "viewed")
CLOSED_STATUSES = ("rejected", "withdrawn")

CHANNELS = ("naukri", "linkedin", "company_site", "ats", "referral", "email")
CHANNEL_LABELS = {
    "naukri": "Naukri",
    "linkedin": "LinkedIn",
    "company_site": "Company site",
    "ats": "ATS",
    "referral": "Referral",
    "email": "Email",
}
_CHANNEL_ALIASES = {
    "company site": "company_site",
    "company website": "company_site",
    "careers page": "company_site",
    "career site": "company_site",
    "website": "company_site",
    "greenhouse": "ats",
    "lever": "ats",
    "ashby": "ats",
    "workday": "ats",
    "mail": "email",
    "e-mail": "email",
}

# Job sources recognised from "Apply Via" or the link's domain.
BOARD_SOURCES = ("naukri", "linkedin", "greenhouse", "lever", "ashby", "workday")
_DOMAIN_SOURCES = (
    ("naukri.com", "naukri"),
    ("linkedin.com", "linkedin"),
    ("greenhouse.io", "greenhouse"),
    ("lever.co", "lever"),
    ("ashbyhq.com", "ashby"),
    ("myworkdayjobs.com", "workday"),
    ("workday.com", "workday"),
)

# Extra header spellings accepted on import (after normalisation).
HEADER_ALIASES = {
    "naukri job id": "job_id",
    "job id": "job_id",
    "response/notes": "notes",
    "response / notes": "notes",
    "notes": "notes",
    "response": "notes",
    "exp asked": "exp_asked",
    "experience": "exp_asked",
    "follow up date": "follow_up_date",
    "follow-up": "follow_up_date",
    "date": "date_applied",
    "applied on": "date_applied",
    "title": "role",
    "url": "link",
    "sr no": "num",
    "s.no": "num",
}
_EXP_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_EXP_ONE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(\+)?")


def normalise_header(text) -> str:
    """Lower-case a header, collapse spaces and tighten spaces around '/'."""
    value = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return re.sub(r"\s*/\s*", "/", value)


_CANONICAL = {normalise_header(header): key for key, header in COLUMNS}


def header_key(text) -> str | None:
    """Map a sheet header to a row key, accepting the aliases."""
    name = normalise_header(text)
    if not name:
        return None
    return _CANONICAL.get(name) or HEADER_ALIASES.get(name)


def status_from_text(text) -> str | None:
    """Turn a label or enum value into a status; None when blank.

    Raises ValueError for unknown statuses.
    """
    value = str(text or "").strip()
    if not value:
        return None
    lowered = value.lower().replace("-", " ").replace("_", " ")
    if lowered in LABEL_STATUSES:
        return LABEL_STATUSES[lowered]
    raise ValueError(f"unknown status {value!r}")


def channel_from_text(text) -> str | None:
    """Map an "Apply Via" value to a channel; unknown values are kept as written."""
    value = str(text or "").strip()
    if not value:
        return None
    lowered = value.lower()
    for channel, label in CHANNEL_LABELS.items():
        if lowered in (channel, label.lower()):
            return channel
    return _CHANNEL_ALIASES.get(lowered, value)


def channel_label(channel: str | None) -> str | None:
    if not channel:
        return None
    return CHANNEL_LABELS.get(channel, channel)


def source_for(apply_via, link) -> str:
    """Job source from "Apply Via" when it names a board, else the link domain."""
    via = str(apply_via or "").strip().lower()
    if via in BOARD_SOURCES:
        return via
    host = (urlparse(str(link or "").strip()).hostname or "").lower()
    for domain, source in _DOMAIN_SOURCES:
        if host == domain or host.endswith("." + domain):
            return source
    return "manual"


def parse_exp(text) -> tuple[float | None, float | None]:
    """Read "3-5", "2 to 4 yrs", "5+" or "4" as (min, max)."""
    value = str(text or "").strip()
    if not value:
        return None, None
    match = _EXP_RE.search(value)
    if match:
        return float(match.group(1)), float(match.group(2))
    match = _EXP_ONE_RE.search(value)
    if not match:
        return None, None
    low = float(match.group(1))
    return (low, None) if match.group(2) else (low, low)


def format_exp(exp_min, exp_max) -> str | None:
    """Inverse of parse_exp."""
    if exp_min is None and exp_max is None:
        return None
    if exp_max is None:
        return f"{_num(exp_min)}+"
    if exp_min is None:
        return f"0-{_num(exp_max)}"
    if float(exp_min) == float(exp_max):
        return _num(exp_min)
    return f"{_num(exp_min)}-{_num(exp_max)}"


def _num(value) -> str:
    number = float(value)
    return str(int(number)) if number.is_integer() else f"{number:g}"


def clean_text(value) -> str | None:
    """Strip text cells; blanks become None; whole floats lose their '.0'."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


# -------------------------------------------------------------- formula injection

# A spreadsheet treats a cell that starts with one of these as a formula (CSV
# injection). Exports prefix such text with an apostrophe; imports remove it again.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
QUOTE = "'"
SAFE_LINK_SCHEMES = ("http://", "https://")


def escape_cell(value):
    """Prefix text that a spreadsheet would run as a formula with an apostrophe.

    Text that already starts with an apostrophe followed by a formula character or
    another apostrophe is prefixed too, so `unescape_cell` restores every value exactly.
    """
    if not isinstance(value, str) or not value:
        return value
    if value.startswith(FORMULA_PREFIXES) or (
        value.startswith(QUOTE) and value[1:2] and value[1:2] in (*FORMULA_PREFIXES, QUOTE)
    ):
        return QUOTE + value
    return value


def unescape_cell(value):
    """Undo `escape_cell`: drop the apostrophe it added; other text is unchanged."""
    if isinstance(value, str) and value.startswith(QUOTE) and value[1:2] and value[1:2] in (*FORMULA_PREFIXES, QUOTE):
        return value[1:]
    return value


def safe_link(value) -> str | None:
    """The link when it is an http(s) URL (safe to make clickable), else None."""
    text = str(value or "").strip()
    return text if text.lower().startswith(SAFE_LINK_SCHEMES) else None
