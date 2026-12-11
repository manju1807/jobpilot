"""Resume text -> candidate facts (provenance `resume_extracted`).

Extracts name, email, phone, links (GitHub, LinkedIn, portfolio), location, skills
from the shared synonyms vocabulary, experience entries with dates and total
months, and education. Every value comes from the resume text itself; nothing is
guessed beyond simple parsing, so the facts can carry `resume_extracted`.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..scoring import jdmatch
from . import sections

EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])")
PHONE_RE = re.compile(r"(?<![\w+])(\+\d{1,3}[\s\-.]?)?(?:\(?\d{2,5}\)?[\s\-.]?)?\d{3,5}[\s\-.]?\d{3,5}(?!\w)")
URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s|,;)\]]*)?", re.I)
SITE_RE = re.compile(
    r"(?<![\w@.])(?:https?://[^\s|,;)\]]+|(?:www\.)?(?:[a-z0-9-]{2,}\.)+"
    r"(?:com|io|dev|me|app|net|org|in|co|xyz|site|page|tech|ai|codes)(?:/[^\s|,;)\]]*)?)(?![\w.])")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_\-%]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_\-]+/?", re.I)
LOCATION_LABEL_RE = re.compile(r"^\s*(?:location|address|city|based in)\s*[:\-]\s*(.+)$", re.I)
NAME_RE = re.compile(r"^[A-Z][A-Za-z'\-.]+(?:\s+[A-Z][A-Za-z'\-.]*){1,3}$")
MIN_PHONE_DIGITS, MAX_PHONE_DIGITS = 10, 15
SCORE_RE = re.compile(r"\b(?:cgpa|gpa|cpi|percentage|score)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*(\d{1,3}))?|(\d{2}(?:\.\d{1,2})?)\s*%", re.I)
YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
DEGREE_LEVEL_NAMES = {1: "Diploma", 2: "Bachelor's", 3: "Master's", 4: "PhD"}
_SEPARATORS_RE = re.compile(r"\s*[|•·–]\s*|\s{2,}|\s+-\s+")


def extract_facts(text: str, *, today: date | None = None) -> dict[str, Any]:
    """Return {fact_key: value} for everything found in resume text."""
    parsed = sections.parse(text)
    facts: dict[str, Any] = {}
    facts.update(contact_facts(parsed, text))
    facts.update(skill_facts(parsed, text))
    facts.update(experience_facts(parsed, today))
    facts.update(education_facts(parsed))
    return {key: value for key, value in facts.items() if value not in (None, "", [], {})}


# -------------------------------------------------------------------- contact


def find_email(text: str) -> str | None:
    found = EMAIL_RE.search(text or "")
    return found.group(0) if found else None


def find_phone(text: str) -> str | None:
    for found in PHONE_RE.finditer(text or ""):
        candidate = found.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        if MIN_PHONE_DIGITS <= len(digits) <= MAX_PHONE_DIGITS and not YEAR_RANGE_LIKE.search(candidate):
            return re.sub(r"\s+", " ", candidate)
    return None


YEAR_RANGE_LIKE = re.compile(r"(?:19|20)\d{2}\s*[-–]\s*(?:19|20)\d{2}")


def find_links(text: str) -> dict[str, str]:
    """LinkedIn, GitHub and the first other personal site (portfolio) in text."""
    links: dict[str, str] = {}
    linkedin = LINKEDIN_RE.search(text or "")
    github = GITHUB_RE.search(text or "")
    if linkedin:
        links["links.linkedin"] = _https(linkedin.group(0))
    if github:
        links["links.github"] = _https(github.group(0))
    without_emails = EMAIL_RE.sub(" ", text or "")
    for found in SITE_RE.finditer(without_emails):
        url = found.group(0).rstrip(".")
        if not any(host in url.lower() for host in ("linkedin.com", "github.com")):
            links["links.portfolio"] = _https(url)
            break
    return links


def _https(url: str) -> str:
    url = url.rstrip("/")
    return url if url.lower().startswith("http") else "https://" + url


def find_name(preamble: tuple[str, ...]) -> str | None:
    for line in preamble[:4]:
        candidate = line.strip("# *").strip()
        if EMAIL_RE.search(candidate) or any(ch.isdigit() for ch in candidate):
            continue
        if NAME_RE.match(candidate) and not sections.ROLE_NOUN_RE.search(candidate):
            return candidate
    return None


def find_location(preamble: tuple[str, ...]) -> str | None:
    for line in preamble[:6]:
        labelled = LOCATION_LABEL_RE.match(line)
        if labelled:
            return labelled.group(1).strip()
    for line in preamble[:6]:
        for part in _SEPARATORS_RE.split(line):
            part = part.strip(" *")
            if _location_like(part):
                return part
    return None


def _location_like(part: str) -> bool:
    if not part or EMAIL_RE.search(part) or URL_RE.fullmatch(part) or any(ch.isdigit() for ch in part):
        return False
    if sections.ROLE_NOUN_RE.search(part) or "," not in part:
        return False
    words = part.replace(",", " ").split()
    return 2 <= len(words) <= 5 and all(word[:1].isupper() for word in words)


def contact_facts(parsed: sections.ParsedResume, text: str) -> dict[str, Any]:
    head = "\n".join(parsed.preamble) or text[:600]
    facts: dict[str, Any] = {
        "identity.name": find_name(parsed.preamble),
        "contact.email": find_email(head) or find_email(text),
        "contact.phone": find_phone(head) or find_phone(text),
        "location.current_city": find_location(parsed.preamble),
    }
    facts.update(find_links(text))
    return facts


# --------------------------------------------------------------------- skills


def skill_slug(name: str) -> str:
    """Fact-key slug for a canonical skill: 'node.js' -> 'nodejs', 'c++' -> 'cpp'."""
    special = {".net": "dotnet", "c++": "cpp", "c#": "csharp", "f#": "fsharp"}
    if name in special:
        return special[name]
    slug = name.lower().replace("+", "p").replace("#", "sharp").replace(".", "")
    return re.sub(r"[^a-z0-9]+", "_", slug).strip("_") or "skill"


def strip_links(text: str) -> str:
    """Remove emails and URLs so a github.com link does not count as the skill 'git'."""
    text = EMAIL_RE.sub(" ", text or "")
    for pattern in (LINKEDIN_RE, GITHUB_RE, SITE_RE):
        text = pattern.sub(" ", text)
    return re.sub(r"(?:https?://|www\.)\S+", " ", text)


def skills_in(text: str) -> list[str]:
    """Canonical skills (from skill-synonyms.json) that appear in text, ignoring links."""
    clean = strip_links(text)
    return [term for term in jdmatch.load_synonyms() if jdmatch.count_term(term, clean)]


def skill_facts(parsed: sections.ParsedResume, text: str) -> dict[str, Any]:
    bullet_text = strip_links("\n".join(sections.evidence_bullets(parsed)))
    skills_text = strip_links(parsed.section_text("skills"))
    facts: dict[str, Any] = {}
    for term in skills_in(text):
        if term in jdmatch.SOFT_SKILLS:
            continue
        if jdmatch.count_term(term, bullet_text):
            where = "bullets"
        elif jdmatch.count_term(term, skills_text):
            where = "skills"
        else:
            where = "elsewhere"
        facts[f"skills.{skill_slug(term)}"] = {"name": term, "where": where}
    return facts


# ----------------------------------------------------------------- experience


def experience_facts(parsed: sections.ParsedResume, today: date | None = None) -> dict[str, Any]:
    found = sections.experience_entries(parsed, today)
    dated = [entry for entry in found if entry.start]
    if not found:
        return {}
    ranges = []
    for entry in dated:
        start = sections.parse_date(entry.start)
        end = sections.parse_date(entry.end, end=True) if entry.end else _this_month(today)
        if start and end:
            ranges.append((start, end))
    latest = _most_recent(dated) or found[0]
    return {
        "experience.entries": [entry.as_dict() for entry in found],
        "experience.total_months": sections.total_months(ranges) if ranges else None,
        "experience.current_title": latest.title if latest.current else None,
        "experience.current_company": latest.company if latest.current else None,
        "experience.latest_title": latest.title,
    }


def _this_month(today: date | None) -> date:
    today = today or date.today()
    return date(today.year, today.month, 1)


def _most_recent(dated: list[sections.Entry]) -> sections.Entry | None:
    current = [entry for entry in dated if entry.current]
    if current:
        return current[0]
    return max(dated, key=lambda entry: entry.end or "", default=None)


# ------------------------------------------------------------------ education


def education_facts(parsed: sections.ParsedResume) -> dict[str, Any]:
    section = parsed.section("education")
    if section is None:
        return {}
    found = [_education_entry(lines) for lines in _education_groups(section.lines)]
    found = [item for item in found if item.get("degree") or item.get("institution")]
    levels = [item["level_rank"] for item in found if item.get("level_rank")]
    for item in found:
        item.pop("level_rank", None)
    return {
        "education.entries": found,
        "education.highest_degree": DEGREE_LEVEL_NAMES.get(max(levels)) if levels else None,
    }


def _education_groups(lines: tuple[str, ...]) -> list[list[str]]:
    groups: list[list[str]] = []
    for line in lines:
        clean = sections.strip_bullet(line)
        starts_new = jdmatch.degree_level(clean) is not None and (
            not groups or any(jdmatch.degree_level(item) for item in groups[-1]))
        if starts_new or not groups:
            groups.append([clean])
        else:
            groups[-1].append(clean)
    return groups


def _education_entry(lines: list[str]) -> dict[str, Any]:
    joined = " | ".join(lines)
    level = jdmatch.degree_level(joined)
    degree_line = next((line for line in lines if jdmatch.degree_level(line)), None)
    institution = next((line for line in lines if re.search(
        r"\b(university|college|institute|school|iit|nit|academy|polytechnic)\b", line, re.I)), None)
    years = YEAR_RE.findall(joined)
    score = SCORE_RE.search(joined)
    entry: dict[str, Any] = {
        "level": DEGREE_LEVEL_NAMES.get(level) if level else None,
        "degree": _first_part(degree_line) if degree_line else None,
        "field": _field_of(degree_line or ""),
        "institution": _institution_part(institution) if institution else None,
        "year": years[-1] if years else None,
        "level_rank": level,
    }
    entry.update(_score_parts(score))
    return {key: value for key, value in entry.items() if value is not None}


def _first_part(line: str) -> str:
    return re.split(r"\s+[|–—]\s+|\s*\|\s*|,\s+(?=[A-Z])", line.replace("**", ""))[0].strip(" *#")


def _institution_part(line: str) -> str:
    for part in re.split(r"\s*\|\s*|\s+[–—-]\s+|,\s+", line.replace("**", "")):
        if re.search(r"\b(university|college|institute|school|iit|nit|academy|polytechnic)\b", part, re.I):
            return part.strip(" *#")
    return line.strip(" *#")


def _field_of(line: str) -> str | None:
    found = re.search(r"\b(?:in|of)\s+([A-Z][A-Za-z &]+?)(?:\s*[|,(–—-]|$)", line)
    return found.group(1).strip() if found else None


def _score_parts(found: re.Match | None) -> dict[str, Any]:
    if not found:
        return {}
    if found.group(3):
        return {"score_type": "Percentage", "score_value": found.group(3)}
    scale = found.group(2)
    if scale and scale == "100":
        return {"score_type": "Percentage", "score_value": found.group(1)}
    return {"score_type": "CGPA", "score_value": found.group(1), "cgpa_scale": scale or "10"}
