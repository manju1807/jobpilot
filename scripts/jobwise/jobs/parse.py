"""Deterministic job-description parsers (architecture.md sections 5 and 12).

Turns pasted or fetched JD text into job fields: company, title, location, remote,
experience range, salary (annualised, with currency), posting date and notice
requirement. Every parser is pure (no I/O) so it can be unit-tested with fixed text.

Salary amounts are stored in base currency units per year: "12-18 LPA" gives
1,200,000 to 1,800,000 INR; "$40/hour" gives 83,200 USD (2,080 hours).
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

from ..scoring import jdmatch

# --------------------------------------------------------------------- HTML strip

BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article", "header",
    "footer", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "dd", "dt",
}
SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "head", "form", "button"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip_depth += 1
        elif tag in BLOCK_TAGS and not self.skip_depth:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        elif tag in BLOCK_TAGS and not self.skip_depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    """Strip tags, scripts and styles from HTML and return readable plain text."""
    parser = _TextExtractor()
    parser.feed(markup or "")
    parser.close()
    return tidy_text("".join(parser.parts))


def tidy_text(text: str) -> str:
    """Collapse runs of spaces and blank lines; strip each line."""
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in (text or "").splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def unescape_html(text: str) -> str:
    """Greenhouse returns entity-encoded HTML; decode it before stripping tags."""
    return html.unescape(text or "")


# ------------------------------------------------------------------ labelled lines

_LABEL_SEP = r"\s*[:\-–|]\s*"


def labelled(text: str, labels: tuple[str, ...]) -> str | None:
    """Value of the first `Label: value` line whose label is in ``labels``."""
    names = "|".join(re.escape(label) for label in labels)
    pattern = re.compile(rf"^\s*[*#\-\s]*(?:{names})\**{_LABEL_SEP}\**(.+?)\**\s*$", re.I | re.M)
    found = pattern.search(text or "")
    return found.group(1).strip() if found else None


TITLE_LABELS = ("job title", "title", "role", "position", "designation", "job role")
COMPANY_LABELS = ("company", "company name", "employer", "organisation", "organization", "hiring company")
LOCATION_LABELS = ("location", "job location", "locations", "work location", "office location", "based in", "city")
_AT_COMPANY_RE = re.compile(r"^(?P<title>.{3,80}?)\s+(?:at|@)\s+(?P<company>[A-Z][\w&.,' \-]{1,60})$")
_ABOUT_RE = re.compile(r"^\s*#*\s*[Aa]bout\s+(?!the\b|us\b|you\b|this\b|our\b|role\b|team\b|job\b)([A-Z][\w&.' \-]{1,50}?)\s*:?\s*$", re.M)


def parse_title(text: str) -> str | None:
    value = labelled(text, TITLE_LABELS)
    if value:
        return value[:200]
    for line in _head_lines(text):
        found = _AT_COMPANY_RE.match(line)
        if found and jdmatch.ROLE_NOUN_RE.search(found.group("title")):
            return found.group("title").strip()
    return jdmatch.extract_terms(text).get("title")


def parse_company(text: str) -> str | None:
    value = labelled(text, COMPANY_LABELS)
    if value:
        return value[:120]
    for line in _head_lines(text):
        found = _AT_COMPANY_RE.match(line)
        if found:
            return found.group("company").strip(" .,")
    about = _ABOUT_RE.search(text or "")
    return about.group(1).strip() if about else None


def parse_location(text: str) -> str | None:
    value = labelled(text, LOCATION_LABELS)
    return value[:160] if value else None


def _head_lines(text: str, count: int = 5) -> list[str]:
    lines = [line.strip(" #*\t") for line in (text or "").splitlines() if line.strip()]
    return lines[:count]


# ------------------------------------------------------------------------ remote

_REMOTE_LABEL = ("remote", "workplace", "workplace type", "work mode", "work type", "mode of work")
_NOT_REMOTE_RE = re.compile(r"\b(not remote|no remote|non[\s\-]remote|on[\s\-]?site|in[\s\-]office|work from office|wfo)\b", re.I)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.I)
_REMOTE_RE = re.compile(r"\b(fully remote|100% remote|remote[\s\-](first|friendly|role|position|ok)|work from home|wfh|remote)\b", re.I)


def parse_remote(text: str, location: str | None = None) -> int | None:
    """1 for fully remote, 0 for on-site or hybrid, None when the text does not say."""
    label = labelled(text, _REMOTE_LABEL)
    for source in filter(None, (label, location, text)):
        if _NOT_REMOTE_RE.search(source) or _HYBRID_RE.search(source):
            return 0
        if _REMOTE_RE.search(source):
            return 1
    return None


# -------------------------------------------------------------------- experience

_NUM = r"(\d{1,2}(?:\.\d)?)"
_UNIT = r"(?:\+\s*)?(years?|yrs?|months?|mos?)\b"
_RANGE_RE = re.compile(rf"{_NUM}\s*(?:-|–|—|to)\s*{_NUM}\s*\+?\s*{_UNIT}", re.I)
_PLUS_RE = re.compile(rf"{_NUM}\s*\+\s*{_UNIT}", re.I)
_MIN_RE = re.compile(rf"(?:minimum(?: of)?|min\.?|at least|atleast)\s*{_NUM}\s*\+?\s*{_UNIT}", re.I)
_UPTO_RE = re.compile(rf"(?:up to|upto|maximum(?: of)?|max\.?|less than)\s*{_NUM}\s*{_UNIT}", re.I)
_SINGLE_RE = re.compile(rf"{_NUM}\s*{_UNIT}[^.\n]{{0,40}}?\b(?:experience|exp)\b", re.I)
_EXP_LABEL = ("experience", "exp", "experience required", "work experience", "years of experience")
_FRESHER_RE = re.compile(r"\b(freshers?|entry[\s\-]level|no experience (?:required|needed)|graduate trainee)\b", re.I)


def _years(value: str, unit: str) -> float:
    number = float(value)
    years = number / 12 if unit.lower().startswith("mo") else number
    return round(years, 2)


def parse_experience(text: str) -> tuple[float | None, float | None]:
    """(min_years, max_years) from '2-5 Yrs', '3+ years', 'minimum 4 years', 'fresher'."""
    label = labelled(text, _EXP_LABEL)
    if label:
        found = _first_experience(label, labelled_line=True)
        if found != (None, None):
            return found
    found = _first_experience(text or "", labelled_line=False)
    if found != (None, None):
        return found
    if _FRESHER_RE.search(text or ""):
        return 0.0, 1.0
    return None, None


_EXP_CONTEXT_RE = re.compile(r"\b(experience|exp)\b", re.I)


def _usable(match: re.Match, unit: str, text: str, labelled_line: bool) -> bool:
    """Month figures in free text count only next to the word experience (not notice periods)."""
    if labelled_line or not unit.lower().startswith("mo"):
        return True
    return bool(_EXP_CONTEXT_RE.search(text[match.start():match.end() + 40]))


def _first_experience(text: str, *, labelled_line: bool) -> tuple[float | None, float | None]:
    for match in _RANGE_RE.finditer(text):
        if _usable(match, match.group(3), text, labelled_line):
            low, high = _years(match.group(1), match.group(3)), _years(match.group(2), match.group(3))
            return (min(low, high), max(low, high))
    for pattern, kind in ((_MIN_RE, "min"), (_PLUS_RE, "min"), (_UPTO_RE, "max"), (_SINGLE_RE, "min")):
        for match in pattern.finditer(text):
            if _usable(match, match.group(2), text, labelled_line):
                years = _years(match.group(1), match.group(2))
                return (years, None) if kind == "min" else (0.0, years)
    return None, None


# ------------------------------------------------------------------------ salary

PERIOD_FACTORS = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}
UNIT_FACTORS = {
    "k": 1e3, "l": 1e5, "lpa": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
    "cr": 1e7, "crore": 1e7, "crores": 1e7, "m": 1e6, "mn": 1e6, "million": 1e6,
}
INR_UNITS = {"l", "lpa", "lakh", "lakhs", "lac", "lacs", "cr", "crore", "crores"}
_CURRENCIES = (
    (r"CA\$|C\$|CAD", "CAD"), (r"A\$|AUD", "AUD"), (r"S\$|SGD", "SGD"), (r"US\$|USD|\$", "USD"),
    (r"₹|Rs\.?|INR", "INR"), (r"€|EUR", "EUR"), (r"£|GBP", "GBP"), (r"AED", "AED"),
)
_CUR = "|".join(pattern for pattern, _ in _CURRENCIES)
_AMOUNT = (  # "@" becomes the group number (1 or 2)
    rf"(?P<cur@>{_CUR})?\s*(?P<num@>\d{{1,3}}(?:[,.]\d{{2,3}})+|\d+(?:\.\d+)?)\s*"
    r"(?P<unit@>lpa|lakhs?|lacs?|crores?|cr|million|mn|k|l|m)?(?![a-z])"
)
_SEP = r"\s*(?:-|–|—|to)\s*"
_MONEY_RANGE_RE = re.compile(_AMOUNT.replace("@", "1") + _SEP + _AMOUNT.replace("@", "2"), re.I)
_MONEY_ONE_RE = re.compile(_AMOUNT.replace("@", "1"), re.I)
_PERIOD_PATTERNS = (
    ("hour", r"per\s+hour|/\s*(?:hour|hr)\b|hourly|an\s+hour"),
    ("day", r"per\s+day|/\s*day\b|daily|a\s+day"),
    ("week", r"per\s+week|/\s*(?:week|wk)\b|weekly|a\s+week"),
    ("month", r"per\s+month|/\s*(?:month|mo|m)\b|\bp\.?\s?m\b\.?|monthly|a\s+month"),
    ("year", r"per\s+annum|\bp\.?\s?a\b\.?|lpa|per\s+year|/\s*(?:year|yr|annum)\b|annual|yearly|a\s+year|\bctc\b"),
)
SALARY_LABELS = (
    "salary", "salary range", "ctc", "compensation", "pay", "pay range", "package", "stipend",
    "remuneration", "budget", "base salary", "annual salary", "expected ctc",
)
_SALARY_WORD_RE = re.compile(r"\b(salary|ctc|compensation|pay|package|stipend|remuneration)\b", re.I)
_MONEY_HINT_RE = re.compile(rf"(?:{_CUR})\s*\d|\d\s*(?:lpa|lakhs?|lacs?|crores?)\b", re.I)
_NOT_PAY_RE = re.compile(r"\b(fees?|deposit|refundable|reimburse\w*|charges?|penalty|bond)\b", re.I)
_UPTO_MONEY_RE = re.compile(r"\b(up\s*to|upto|max(?:imum)?|not more than)\s*$", re.I)
_FROM_MONEY_RE = re.compile(r"\b(from|starting(?: at| from)?|min(?:imum)?|at least)\s*$", re.I)
INR_MONTHLY_CEILING = 200_000  # a bare INR figure below this with no period is a monthly figure


def _number(raw: str) -> float:
    if re.fullmatch(r"\d{1,3}(?:,\d{2,3})+", raw):
        return float(raw.replace(",", ""))
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        return float(raw.replace(".", ""))
    return float(raw.replace(",", ""))


def _currency(marker: str | None) -> str | None:
    if not marker:
        return None
    for pattern, code in _CURRENCIES:
        if re.fullmatch(pattern, marker, re.I):
            return code
    return None


def _period(segment: str) -> str | None:
    for name, pattern in _PERIOD_PATTERNS:
        if re.search(pattern, segment, re.I):
            return name
    return None


def _segments(text: str) -> list[str]:
    """Lines that state pay: a salary label, or a currency or lakh/crore figure."""
    found = []
    for line in (text or "").splitlines():
        line = line.strip(" \t*#-")
        if not line or not re.search(r"\d|not disclosed|competitive|negotiable", line, re.I):
            continue
        if _NOT_PAY_RE.search(line):
            continue
        if _SALARY_WORD_RE.search(line) or _MONEY_HINT_RE.search(line):
            found.append(line)
    return found


def _amounts(match: re.Match, count: int) -> list[tuple[float, str | None, str | None]]:
    out = []
    for n in range(1, count + 1):
        unit = (match.group(f"unit{n}") or "").lower() or None
        out.append((_number(match.group(f"num{n}")), unit, _currency(match.group(f"cur{n}"))))
    return out


def _scale(values, unit_hint: str | None) -> tuple[list[float], set[str]]:
    units = {unit for _, unit, _ in values if unit}
    shared = unit_hint or (next(iter(units)) if len(units) == 1 else None)
    scaled = [number * UNIT_FACTORS.get(unit or shared or "", 1.0) for number, unit, _ in values]
    return scaled, units | ({shared} if shared else set())


def parse_salary_segment(segment: str) -> dict | None:
    """Parse one pay statement; None when it has no money figure."""
    match = _MONEY_RANGE_RE.search(segment)
    count = 2 if match else 1
    if not match:
        match = next((m for m in _MONEY_ONE_RE.finditer(segment) if _money_like(m, segment)), None)
    if not match:
        return None
    values = _amounts(match, count)
    scaled, units = _scale(values, None)
    currency = next((cur for _, _, cur in values if cur), None) or _currency_in(segment)
    if currency is None and units & INR_UNITS:
        currency = "INR"
    period = _period(segment)
    if period is None and currency == "INR" and not units and max(scaled) < INR_MONTHLY_CEILING:
        period = "month"
    factor = PERIOD_FACTORS[period or "year"]
    low, high = _bounds([value * factor for value in scaled], segment[: match.start()])
    return {"salary_min": low, "salary_max": high, "currency": currency, "period": period or "year"}


def _money_like(match: re.Match, segment: str) -> bool:
    if match.group("cur1") or match.group("unit1"):
        return True
    return bool(_SALARY_WORD_RE.search(segment)) and _number(match.group("num1")) >= 1000


def _currency_in(segment: str) -> str | None:
    found = re.search(rf"({_CUR})", segment, re.I)
    return _currency(found.group(1)) if found else None


def _bounds(values: list[float], before: str) -> tuple[float | None, float | None]:
    values = [round(value, 2) for value in values]
    if len(values) == 2:
        return min(values), max(values)
    if _UPTO_MONEY_RE.search(before):
        return None, values[0]
    if _FROM_MONEY_RE.search(before):
        return values[0], None
    return values[0], values[0]


def parse_salary(text: str) -> dict:
    """First stated salary plus any conflicting figures elsewhere in the text."""
    label = labelled(text, SALARY_LABELS)
    segments = ([label] if label else []) + [s for s in _segments(text) if s != label]
    parsed = [(segment, parse_salary_segment(segment)) for segment in segments]
    numeric = [(segment, item) for segment, item in parsed if item]
    empty = {"salary_text": None, "salary_min": None, "salary_max": None, "currency": None,
             "period": None, "conflicts": []}
    if not numeric:
        return {**empty, "salary_text": label[:200] if label else None}
    first_text, first = numeric[0]
    conflicts = [segment[:200] for segment, item in numeric[1:] if not _agrees(first, item)]
    return {**empty, **first, "salary_text": first_text[:200], "conflicts": conflicts}


def _agrees(one: dict, two: dict) -> bool:
    if one["currency"] and two["currency"] and one["currency"] != two["currency"]:
        return False
    low1, high1 = one["salary_min"] or one["salary_max"], one["salary_max"] or one["salary_min"]
    low2, high2 = two["salary_min"] or two["salary_max"], two["salary_max"] or two["salary_min"]
    return low1 <= high2 * 1.05 and low2 <= high1 * 1.05


# ------------------------------------------------------------------- posted date

POSTED_LABELS = ("posted", "posted on", "date posted", "posting date", "published", "posted date", "job posted")
_POSTED_FREE_RE = re.compile(r"\b(?:posted|published|listed)\s*(?:on|:)?\s*([^\n|]{1,40})", re.I)
_AGO_RE = re.compile(r"(\d+)\s*\+?\s*(hour|day|week|month)s?\s+ago", re.I)
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_DMY_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b")
_MDY_RE = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")
_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})")
_AGO_DAYS = {"hour": 0, "day": 1, "week": 7, "month": 30}


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def parse_posted(text: str, today: date | None = None) -> tuple[str | None, str | None]:
    """(posted_text, posted_at as YYYY-MM-DD) from 'Posted 3 days ago', 'Posted on 12 Nov 2026'."""
    today = today or today_utc()
    value = labelled(text, POSTED_LABELS)
    if not value:
        found = _POSTED_FREE_RE.search(text or "")
        value = found.group(1).strip() if found else None
    if not value:
        return None, None
    posted = posted_date(value, today)
    return value[:80], posted.isoformat() if posted else None


def posted_date(value: str, today: date) -> date | None:
    lowered = value.lower()
    if re.search(r"just now|today|few hours|\bhours? ago|minutes? ago", lowered):
        return today
    if "yesterday" in lowered:
        return today - timedelta(days=1)
    ago = _AGO_RE.search(lowered)
    if ago:
        return today - timedelta(days=int(ago.group(1)) * _AGO_DAYS[ago.group(2).lower()])
    return _absolute_date(value)


def _absolute_date(value: str) -> date | None:
    for regex, order in ((_ISO_RE, "ymd"), (_DMY_RE, "dmy"), (_MDY_RE, "mdy")):
        found = regex.search(value)
        if not found:
            continue
        try:
            if order == "ymd":
                return date(int(found.group(1)), int(found.group(2)), int(found.group(3)))
            day, month = (found.group(1), found.group(2)) if order == "dmy" else (found.group(2), found.group(1))
            month_no = _MONTHS.get(month[:3].lower())
            if month_no:
                return date(int(found.group(3)), month_no, int(day))
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- notice period

_IMMEDIATE_TO_RE = re.compile(r"immediate(?:ly)?\s*(?:joiners?\s*)?(?:to|-|–|or)\s*(\d{1,3})\s*days?", re.I)
_NOTICE_RE = re.compile(
    r"(?:notice\s*period|join(?:ing)?\s+within|joiners?\s+within|available\s+to\s+join\s+within|"
    r"start\s+within)[^.\n\d]{0,30}?(\d{1,3})(?:\s*(?:-|–|to)\s*(\d{1,3}))?\s*(days?|weeks?|months?)", re.I)
_IMMEDIATE_RE = re.compile(r"immediate\s+join(?:er|ers|ing)|join\s+immediately|immediate\s+start", re.I)
_NOTICE_UNIT_DAYS = {"day": 1, "week": 7, "month": 30}


def parse_notice_requirement(text: str) -> int | None:
    """Longest notice period (days) the JD accepts, or None when it does not say."""
    found = _IMMEDIATE_TO_RE.search(text or "")
    if found:
        return int(found.group(1))
    found = _NOTICE_RE.search(text or "")
    if found:
        number = int(found.group(2) or found.group(1))
        return number * _NOTICE_UNIT_DAYS[found.group(3).lower().rstrip("s")]
    return 0 if _IMMEDIATE_RE.search(text or "") else None


# --------------------------------------------------------------------- all fields


def parse_job_text(text: str, today: date | None = None) -> dict:
    """Every field the parsers can find in a JD, plus warnings for the user."""
    location = parse_location(text)
    exp_min, exp_max = parse_experience(text)
    salary = parse_salary(text)
    posted_text, posted_at = parse_posted(text, today)
    fields = {
        "company": parse_company(text), "title": parse_title(text), "location": location,
        "remote": parse_remote(text, location), "exp_min": exp_min, "exp_max": exp_max,
        "salary_text": salary["salary_text"], "salary_min": salary["salary_min"],
        "salary_max": salary["salary_max"], "currency": salary["currency"],
        "posted_text": posted_text, "posted_at": posted_at,
    }
    warnings = [f"conflicting salary figure: {item}" for item in salary["conflicts"]]
    return {"fields": fields, "warnings": warnings, "salary_period": salary["period"]}
