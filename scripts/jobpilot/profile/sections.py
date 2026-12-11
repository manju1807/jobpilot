"""Split resume text into sections, bullets and dated entries.

Shared by `profile.extract` (facts), `scoring.resume` (the 100-point rubric) and
`commands.resume` (ATS preview and tailor-check). Pure functions, stdlib only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

SECTION_ALIASES = {
    "summary": ("summary", "professional summary", "profile", "profile summary", "about", "about me",
                "objective", "career objective", "career summary", "overview"),
    "experience": ("experience", "work experience", "professional experience", "employment",
                   "employment history", "work history", "career history", "relevant experience",
                   "internships", "internship", "internship experience", "experience and internships"),
    "projects": ("projects", "personal projects", "key projects", "academic projects",
                 "selected projects", "side projects", "open source", "open source contributions"),
    "education": ("education", "academic background", "academics", "qualifications",
                  "educational qualifications", "education and training"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "skills & tools",
               "skills and tools", "tech stack", "technologies", "tools", "tools & technologies",
               "tools and technologies", "core competencies", "competencies", "skill set", "skillset",
               "technical expertise", "areas of expertise", "expertise"),
    "certifications": ("certifications", "certificates", "licenses and certifications",
                       "licenses & certifications", "courses"),
    "awards": ("awards", "achievements", "honors", "honours", "awards and achievements",
               "accomplishments"),
    "publications": ("publications", "talks", "talks and publications"),
    "personal": ("personal details", "personal information", "declaration", "hobbies", "interests",
                 "references", "languages", "contact", "contact details", "volunteering", "activities",
                 "extracurricular activities"),
}
STANDARD_SECTIONS = ("summary", "experience", "projects", "education", "skills", "certifications",
                     "awards", "publications")
_HEADING_INDEX = {alias: name for name, aliases in SECTION_ALIASES.items() for alias in aliases}
_HEADING_STRIP = " \t#*=_:|-"
BULLET_RE = re.compile(r"^\s*(?:[-*•·▪◦‣●○■□➢➤►–—]|\d+[.)])\s+")
MONTHS = {name: index for index, names in enumerate(
    (("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",),
     ("jun", "june"), ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"),
     ("oct", "october"), ("nov", "november"), ("dec", "december")), start=1) for name in names}
_MONTH_WORD = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
DATE_TOKEN = rf"(?:{_MONTH_WORD}\s*,?\s*\d{{4}}|\d{{1,2}}\s*/\s*\d{{4}}|\d{{4}}\s*-\s*\d{{2}}(?!\d)|(?:19|20)\d{{2}})"
_PRESENT = r"(?:present|current|now|till\s+date|to\s+date|ongoing|today)"
DATE_RANGE_RE = re.compile(
    rf"(?P<start>{DATE_TOKEN})\s*(?:-|–|—|to|until|till)\s*(?P<end>{DATE_TOKEN}|{_PRESENT})",
    re.I)
SINGLE_DATE_RE = re.compile(DATE_TOKEN, re.I)
ROLE_NOUN_RE = re.compile(
    r"\b(engineer|developer|analyst|manager|designer|scientist|architect|consultant|specialist|"
    r"administrator|tester|lead|intern|sre|devops|programmer|trainee|associate|head|director|"
    r"officer|executive|researcher|sdet|qa|owner|founder|co-founder|contractor|freelancer)\b", re.I)
_SPLIT_RE = re.compile(r"\s+(?:—|–|-|\||@|at)\s+|\s*\|\s*|\s*,\s+|\s*·\s*", re.I)
_LOCATION_HINT_RE = re.compile(r"\b(remote|hybrid|onsite|on-site|india|usa|uk|germany|canada)\b", re.I)


@dataclass(frozen=True)
class Section:
    name: str
    heading: str
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass(frozen=True)
class Entry:
    """One experience or project entry: header lines plus bullets."""

    header: tuple[str, ...]
    bullets: tuple[str, ...]
    title: str | None = None
    company: str | None = None
    start: str | None = None
    end: str | None = None
    current: bool = False
    months: int | None = None
    date_style: str | None = None

    def as_dict(self) -> dict:
        return {key: getattr(self, key) for key in
                ("title", "company", "start", "end", "current", "months")}


@dataclass(frozen=True)
class ParsedResume:
    preamble: tuple[str, ...]
    sections: tuple[Section, ...]
    headings: tuple[str, ...] = field(default_factory=tuple)

    def section(self, name: str) -> Section | None:
        return next((item for item in self.sections if item.name == name), None)

    def section_text(self, *names: str) -> str:
        return "\n".join(item.text for item in self.sections if item.name in names)

    def order(self) -> list[str]:
        return [item.name for item in self.sections]


def heading_name(line: str) -> str | None:
    """Canonical section name when a line is a section heading."""
    stripped = line.strip()
    if not stripped or BULLET_RE.match(stripped) and not stripped.startswith("#"):
        return None
    key = re.sub(r"\s+", " ", stripped.replace("**", "").strip(_HEADING_STRIP).lower())
    key = key.replace("’", "'")
    if not key or len(key.split()) > 5:
        return None
    return _HEADING_INDEX.get(key)


def parse(text: str) -> ParsedResume:
    """Split resume text into a preamble (name/contact) and named sections."""
    preamble: list[str] = []
    sections: list[Section] = []
    current: tuple[str, str, list[str]] | None = None
    unknown_headings: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        name = heading_name(line)
        if name:
            if current:
                sections.append(Section(current[0], current[1], tuple(current[2])))
            current = (name, line.strip(_HEADING_STRIP), [])
            continue
        if line.startswith("#") and current is not None:
            unknown_headings.append(line.strip(_HEADING_STRIP))
        if current is None:
            if line:
                preamble.append(line)
        elif line:
            current[2].append(line)
    if current:
        sections.append(Section(current[0], current[1], tuple(current[2])))
    return ParsedResume(tuple(preamble), tuple(sections), tuple(unknown_headings))


def is_bullet(line: str) -> bool:
    return bool(BULLET_RE.match(line))


def strip_bullet(line: str) -> str:
    return BULLET_RE.sub("", line).strip()


def bullets(lines: tuple[str, ...] | list[str]) -> list[str]:
    return [strip_bullet(line) for line in lines if is_bullet(line)]


# ---------------------------------------------------------------------- dates


def parse_date(token: str, *, end: bool = False) -> date | None:
    """Parse 'Jan 2021', '01/2021', '2021-01' or '2021' (years become Jan, or Dec for an end)."""
    text = token.strip().lower().rstrip(".")
    found = re.match(rf"({_MONTH_WORD})\s*,?\s*(\d{{4}})$", text)
    if found:
        month = MONTHS.get(_month_key(found.group(1)), 1)
        return date(int(found.group(2)), month, 1)
    found = re.match(r"(\d{1,2})\s*/\s*(\d{4})$", text) or re.match(r"(\d{4})\s*-\s*(\d{2})$", text)
    if found:
        first, second = found.groups()
        year, month = (int(second), int(first)) if len(first) <= 2 else (int(first), int(second))
        return date(year, month, 1) if 1 <= month <= 12 else None
    if re.match(r"(19|20)\d{2}$", text):
        return date(int(text), 12 if end else 1, 1)
    return None


def _month_key(word: str) -> str:
    word = word.lower().rstrip(".")
    return word if word in MONTHS else word[:3]


def date_style(token: str) -> str:
    text = token.strip().lower()
    if re.match(_MONTH_WORD, text):
        return "month-name"
    if "/" in text:
        return "mm/yyyy"
    if re.match(r"\d{4}\s*-", text):
        return "yyyy-mm"
    return "year"


def months_between(start: date, end: date) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month + 1)


def find_range(text: str, today: date | None = None) -> dict | None:
    """First date range in text -> {start, end, current, months, style, span}."""
    found = DATE_RANGE_RE.search(text or "")
    if not found:
        return None
    today = today or date.today()
    start = parse_date(found.group("start"))
    end_raw = found.group("end")
    current = bool(re.fullmatch(_PRESENT, end_raw.strip(), re.I))
    end = date(today.year, today.month, 1) if current else parse_date(end_raw, end=True)
    if start is None or end is None or end < start:
        return None
    return {
        "start": start.strftime("%Y-%m"),
        "end": None if current else end.strftime("%Y-%m"),
        "current": current,
        "months": months_between(start, end),
        "style": date_style(found.group("start")),
        "span": found.span(),
        "_start": start,
        "_end": end,
    }


def total_months(ranges: list[tuple[date, date]]) -> int:
    """Total months covered by possibly overlapping (start, end) ranges."""
    merged: list[list[date]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return sum(months_between(start, end) for start, end in merged)


# -------------------------------------------------------------------- entries


def entries(section: Section | None, today: date | None = None) -> list[Entry]:
    """Group a section's lines into entries: non-bullet header lines then bullets."""
    if section is None:
        return []
    groups: list[tuple[list[str], list[str]]] = []
    for line in section.lines:
        if is_bullet(line):
            if not groups:
                groups.append(([], []))
            groups[-1][1].append(strip_bullet(line))
        elif not groups or groups[-1][1]:
            groups.append(([line], []))
        else:
            groups[-1][0].append(line)
    return [_build_entry(header, items, today) for header, items in groups]


def _build_entry(header: list[str], items: list[str], today: date | None) -> Entry:
    joined = " | ".join(header)
    found = find_range(joined, today)
    title, company = split_title_company(joined, found["span"] if found else None)
    if not found:
        return Entry(tuple(header), tuple(items), title, company)
    return Entry(tuple(header), tuple(items), title, company, found["start"], found["end"],
                 found["current"], found["months"], found["style"])


def split_title_company(header: str, span: tuple[int, int] | None) -> tuple[str | None, str | None]:
    """Guess (title, company) from an entry header such as 'Engineer - Acme | 2021 - Present'."""
    text = header if span is None else header[: span[0]] + " " + header[span[1]:]
    text = re.sub(r"[()\[\]]", " ", text.replace("**", "").replace("#", ""))
    parts = [part.strip(" .,:;|") for part in _SPLIT_RE.split(text)]
    parts = [part for part in parts if part and not SINGLE_DATE_RE.fullmatch(part)
             and not _LOCATION_HINT_RE.fullmatch(part)]
    title = next((part for part in parts if ROLE_NOUN_RE.search(part)), None)
    others = [part for part in parts if part != title and not _looks_like_location(part)]
    company = others[0] if others else None
    return title, company


def _looks_like_location(part: str) -> bool:
    return bool(_LOCATION_HINT_RE.search(part)) and len(part.split()) <= 3


def experience_entries(parsed: ParsedResume, today: date | None = None) -> list[Entry]:
    return entries(parsed.section("experience"), today)


def evidence_bullets(parsed: ParsedResume) -> list[str]:
    """Bullets from experience and projects sections."""
    found: list[str] = []
    for name in ("experience", "projects"):
        section = parsed.section(name)
        if section:
            found.extend(bullets(section.lines))
    return found
