"""JD match score (architecture.md section 12).

    score = 100 * sum(w * m) / sum(w)

Weights: required skill 3, title 3, preferred skill 1.5, education requirement 2,
soft skill 0.5. Each term's m is 1.0 when it appears in an experience or project
bullet, 0.6 when it appears only outside bullets (the skills list, or elsewhere
such as the summary), and 0 when absent. Stuffing guard: a term counted more than
3 times in the skills list but never in bullets gets m = 0.3.

Education terms are matched by degree level anywhere in the resume (a higher
degree satisfies a lower one), because degrees live in the Education section,
not in bullets. A named field of study that the resume does not show gives 0.6,
unless the JD accepts a related or equivalent field.

Synonyms come from references/rubrics/skill-synonyms.json.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

WEIGHTS = {"required": 3.0, "title": 3.0, "preferred": 1.5, "education": 2.0, "soft": 0.5}
TERM_TYPES = ("required", "title", "education", "preferred", "soft")  # de-duplication priority
M_BULLET, M_ELSEWHERE, M_STUFFED, M_ABSENT = 1.0, 0.6, 0.3, 0.0
STUFFING_LIMIT = 3
SYNONYMS_PATH = Path(__file__).resolve().parents[3] / "references" / "rubrics" / "skill-synonyms.json"

# Short or common-word skills only count in their usual capitalisation (e.g. "Go", not "go").
CASE_SENSITIVE_FORMS = {
    "go": ("Go",), "r": ("R",), "c": ("C",), "rest": ("REST",), "express": ("Express",),
    "spring": ("Spring",), "swift": ("Swift",), "less": ("LESS",), "dart": ("Dart",),
    "rust": ("Rust",), "chef": ("Chef",), "puppet": ("Puppet",), "excel": ("Excel",),
}
SOFT_SKILLS = (
    "communication", "teamwork", "collaboration", "leadership", "problem solving", "mentoring",
    "ownership", "stakeholder management", "time management", "adaptability",
    "attention to detail", "critical thinking",
)

SKILLS_HEADINGS = {
    "skills", "technical skills", "key skills", "core skills", "skills & tools", "skills and tools",
    "tech stack", "technologies", "tools", "tools & technologies", "tools and technologies",
    "core competencies", "competencies", "skill set", "skillset", "technical expertise",
    "areas of expertise", "expertise",
}
EVIDENCE_HEADINGS = {
    "experience", "work experience", "professional experience", "employment", "employment history",
    "work history", "career history", "relevant experience", "projects", "personal projects",
    "key projects", "academic projects", "selected projects", "side projects", "internships",
    "internship", "internship experience", "open source", "open source contributions",
}
OTHER_HEADINGS = {
    "summary", "professional summary", "profile", "about", "about me", "objective",
    "career objective", "education", "academic background", "qualifications", "certifications",
    "certificates", "awards", "achievements", "honors", "publications", "interests", "hobbies",
    "contact", "personal details", "references", "volunteering", "activities",
}
_BULLET_RE = re.compile(r"^\s*(?:[-*•·▪◦‣●○■□➢➤►–—]|\d+[.)])\s+")
_HEADING_STRIP = " \t#*=_:|"
_INLINE_HEADING_RE = re.compile(r"^\s*\**([A-Za-z &]{3,40}?)\**\s*[:\-–|]\s*(.+)$")

DEGREE_PATTERNS = {
    4: (r"ph\.?\s?d\.?", r"doctorate", r"doctoral"),
    # "master" only with a degree context: "Master's", "Masters in", "Master of Science",
    # "master's degree". "Scrum Master", "master data" and "master the craft" are not degrees.
    3: (r"(?<!scrum\s)master's(?!\s+(?:data|branch|node|key))",
        r"(?<!scrum\s)masters?'?(?=\s+(?:degree|of\s+(?:science|arts|engineering|technology|"
        r"business|computer|commerce|management|applications|education|fine|public)))",
        r"(?<!scrum\s)masters'?(?=\s+in\s+[a-z])",
        r"m\.?\s?tech", r"m\.e\.?", r"m\.?\s?sc", r"m\.s\.", r"mba", r"mca",
        r"post[\s\-]?graduate"),
    2: (r"bachelor'?s?", r"b\.?\s?tech", r"b\.e\.?", r"b\.?\s?sc", r"b\.s\.", r"b\.a\.",
        r"b\.?\s?com", r"bca", r"under[\s\-]?graduate"),
    1: (r"diploma",),
}
DEGREE_CASE_SENSITIVE = {3: (r"MS(?!\s*(?:Office|Excel|Word|SQL|Teams|Project|Dynamics|Azure))",
                             r"Master(?=\s+in\s+[A-Z])"), 2: (r"BS", r"BA")}
FIELDS = {
    "computer science": ("computer science", "cse", "cs"),
    "computer engineering": ("computer engineering",),
    "information technology": ("information technology",),
    "software engineering": ("software engineering",),
    "computer applications": ("computer applications",),
    "information systems": ("information systems",),
    "data science": ("data science",),
    "electronics": ("electronics",),
    "electrical": ("electrical",),
    "mathematics": ("mathematics", "maths"),
    "statistics": ("statistics",),
    "physics": ("physics",),
    "economics": ("economics",),
}
LENIENT_FIELD_RE = re.compile(r"\b(related|equivalent|similar|any|relevant|other)\b", re.I)
SENIORITY_RE = re.compile(
    r"\b(senior|sr|junior|jr|staff|principal|associate|trainee|"
    r"i{1,3}|iv|level\s*\d+|l\d)\b\.?", re.I)


# ----------------------------------------------------------------------- synonyms


@lru_cache(maxsize=4)
def load_synonyms(path: str | None = None) -> dict[str, tuple[str, ...]]:
    """Return {canonical: (aliases...)} from skill-synonyms.json."""
    raw = json.loads(Path(path or SYNONYMS_PATH).read_text(encoding="utf-8"))
    return {key.lower(): tuple(alias.lower() for alias in aliases) for key, aliases in raw.items()}


@lru_cache(maxsize=4)
def _alias_index(path: str | None = None) -> dict[str, str]:
    index = {}
    for canonical, aliases in load_synonyms(path).items():
        index[canonical] = canonical
        for alias in aliases:
            index[alias] = canonical
    return index


def canonical(term: str) -> str:
    """Canonical skill name for a term (the normalised term itself when unknown)."""
    key = _normalise(term)
    return _alias_index().get(key, key)


def _normalise(text: str) -> str:
    text = text.replace("–", "-").replace("—", "-").replace("’", "'")
    return re.sub(r"\s+", " ", text.strip().lower())


# ------------------------------------------------------------------------ matching


def _variant_regex(variant: str) -> str:
    parts = [re.escape(part) for part in variant.split(" ")]
    return r"[\s\-]+".join(parts)


@lru_cache(maxsize=4096)
def term_matcher(term: str) -> tuple[re.Pattern | None, re.Pattern | None]:
    """Compiled (case-insensitive, case-sensitive) patterns for a skill term."""
    key = canonical(term)
    synonyms = load_synonyms()
    variants = [key, *synonyms.get(key, ())] if key in synonyms else [key]
    strict = CASE_SENSITIVE_FORMS.get(key, ())
    loose = [v for v in variants if not (strict and v == key)]
    loose_re = strict_re = None
    if loose:
        body = "|".join(_variant_regex(v) for v in sorted(loose, key=len, reverse=True))
        loose_re = re.compile(rf"(?<![\w+#.])(?:{body})(?![\w+#]|\.\w)", re.I)
    if strict:
        body = "|".join(re.escape(v) for v in strict)
        strict_re = re.compile(rf"(?<![\w+#.\-])(?:{body})(?![\w+#\-&]|\.\w)")
    return loose_re, strict_re


def count_term(term: str, text: str) -> int:
    """Number of times a skill term (or a synonym) appears in text."""
    total = 0
    for pattern in term_matcher(term):
        if pattern is not None:
            total += len(pattern.findall(text))
    return total


# ------------------------------------------------------------------ resume zones


def _heading_category(line: str) -> str | None:
    key = _normalise(line.strip(_HEADING_STRIP).replace("**", ""))
    if len(key.split()) > 5:
        return None
    if key in SKILLS_HEADINGS:
        return "skills"
    if key in EVIDENCE_HEADINGS:
        return "bullets"
    if key in OTHER_HEADINGS:
        return "other"
    return None


def split_resume(text: str) -> dict[str, str]:
    """Split resume text into bullets, skills and other zones (joined text)."""
    zones: dict[str, list[str]] = {"bullets": [], "skills": [], "other": []}
    section = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        category = _heading_category(line)
        if category:
            section = category
            continue
        inline = _INLINE_HEADING_RE.match(line)
        if inline and _heading_category(inline.group(1)) == "skills":
            zones["skills"].append(inline.group(2))
        elif section:
            zones[section].append(line)
        else:
            zones["bullets" if _BULLET_RE.match(line) else "other"].append(line)
    return {zone: "\n".join(lines) for zone, lines in zones.items()}


def _classify(counts: dict[str, int]) -> tuple[float, str]:
    if counts["bullets"]:
        return M_BULLET, "bullets"
    if counts["skills"] > STUFFING_LIMIT:
        return M_STUFFED, "stuffed"
    if counts["skills"]:
        return M_ELSEWHERE, "skills"
    if counts["other"]:
        return M_ELSEWHERE, "elsewhere"
    return M_ABSENT, "absent"


def match_skill(term: str, zones: dict[str, str]) -> tuple[float, str]:
    counts = {zone: count_term(term, text) for zone, text in zones.items()}
    return _classify(counts)


# ------------------------------------------------------------------------- title


_TITLE_COMPOUNDS = {
    "frontend": r"front[\s\-]?end",
    "backend": r"back[\s\-]?end",
    "fullstack": r"full[\s\-]?stack",
    "engineer": r"(?:engineer|developer)",
    "developer": r"(?:developer|engineer)",
}


def title_core(title: str) -> str:
    """Strip seniority and qualifiers: 'Senior Front-end Engineer - Payments' -> 'frontend engineer'."""
    head = re.split(r"\s[-\u2013|/]\s|[(,|]", title, maxsplit=1)[0]
    head = SENIORITY_RE.sub(" ", head)
    head = re.sub(r"[^\w+#.\s\-]", " ", _normalise(head))
    head = re.sub(r"\b(front|back)[\s\-]?end\b", r"\1end", head)
    head = re.sub(r"\bfull[\s\-]?stack\b", "fullstack", head)
    return _normalise(head)


def _title_regex(core: str) -> re.Pattern:
    words = [_TITLE_COMPOUNDS.get(word, re.escape(word)) for word in core.split()]
    return re.compile(r"(?<![\w])" + r"[\s\-/]+".join(words) + r"(?![\w])", re.I)


def match_title(title: str, zones: dict[str, str]) -> tuple[float, str]:
    core = title_core(title)
    if not core:
        return M_ABSENT, "absent"
    pattern = _title_regex(core)
    counts = {zone: len(pattern.findall(text)) for zone, text in zones.items()}
    return _classify(counts)


# --------------------------------------------------------------------- education


def _degree_regexes() -> list[tuple[int, re.Pattern]]:
    compiled = []
    for level, patterns in DEGREE_PATTERNS.items():
        for pattern in patterns:
            compiled.append((level, re.compile(rf"(?<![\w.]){pattern}(?!\w)", re.I)))
    for level, patterns in DEGREE_CASE_SENSITIVE.items():
        for pattern in patterns:
            compiled.append((level, re.compile(rf"(?<![\w.]){pattern}(?!\w)")))
    return compiled


_DEGREES = _degree_regexes()


def degree_level(text: str) -> int | None:
    """Highest degree level mentioned (1 diploma, 2 bachelor, 3 master, 4 doctorate)."""
    levels = [level for level, pattern in _DEGREES if pattern.search(text or "")]
    return max(levels) if levels else None


def _fields_in(text: str) -> set[str]:
    found = set()
    for field, forms in FIELDS.items():
        if any(re.search(rf"(?<![\w]){re.escape(form)}(?![\w])", text, re.I) for form in forms):
            found.add(field)
    return found


def match_education(requirement: str, resume_text: str) -> tuple[float, str]:
    wanted = degree_level(requirement)
    if wanted is None:
        found = re.search(rf"(?<![\w]){_variant_regex(_normalise(requirement))}(?![\w])", resume_text, re.I)
        return (M_BULLET, "education") if found else (M_ABSENT, "absent")
    have = degree_level(resume_text)
    if have is None or have < wanted:
        return M_ABSENT, "absent"
    fields = _fields_in(requirement)
    if fields and not LENIENT_FIELD_RE.search(requirement) and not fields & _fields_in(resume_text):
        return M_ELSEWHERE, "degree-other-field"
    return M_BULLET, "education"


# ------------------------------------------------------------------------- terms


def _as_list(value: Any, splitter: str) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else re.split(splitter, str(value))
    cleaned = [_BULLET_RE.sub("", str(item)).strip(" \t.-") for item in items if item is not None]
    return [item for item in cleaned if item]


def collect_terms(jd: dict) -> list[tuple[str, str]]:
    """De-duplicated (type, term) pairs in priority order required > title > education > preferred > soft."""
    splitters = {"required": r"[,;\n•|]|\s+and\s+", "preferred": r"[,;\n•|]|\s+and\s+",
                 "soft": r"[,;\n•|]|\s+and\s+", "education": r"[;\n]", "title": r"\n"}
    seen: set[str] = set()
    terms = []
    for kind in TERM_TYPES:
        for item in _as_list(jd.get(kind), splitters[kind]):
            key = _normalise(item) if kind in ("title", "education") else canonical(item)
            if key in seen:
                continue
            seen.add(key)
            terms.append((kind, item if kind in ("title", "education") else key))
    return terms


def score(resume_text: str, jd: dict) -> dict:
    """Score a resume against JD terms.

    ``jd`` keys: required, preferred, title, education, soft (each a list or a
    comma/newline separated string). Returns the score (None when the JD has no
    terms), per-term m values, matched and missing terms, and the weights used.
    """
    zones = split_resume(resume_text)
    results = []
    for kind, term in collect_terms(jd or {}):
        if kind == "title":
            m, where = match_title(term, zones)
        elif kind == "education":
            m, where = match_education(term, resume_text or "")
        else:
            m, where = match_skill(term, zones)
        results.append({"term": term, "type": kind, "weight": WEIGHTS[kind], "m": m, "where": where})
    total = sum(item["weight"] for item in results)
    earned = sum(item["weight"] * item["m"] for item in results)
    return {
        "score": round(100.0 * earned / total, 1) if total else None,
        "earned_weight": round(earned, 3),
        "total_weight": total,
        "weights": dict(WEIGHTS),
        "terms": results,
        "matched": [_brief(item) for item in results if item["m"] > 0],
        "missing": [_brief(item) for item in results if item["m"] == 0],
    }


def _brief(item: dict) -> dict:
    return {"term": item["term"], "type": item["type"], "m": item["m"]}


# -------------------------------------------------------------------- extraction

TITLE_LINE_RE = re.compile(r"^\s*(?:job\s+title|title|role|position|designation)\s*[:\-–]\s*(.+)$", re.I)
ROLE_NOUN_RE = re.compile(
    r"\b(engineer|developer|analyst|manager|designer|scientist|architect|consultant|specialist|"
    r"administrator|tester|lead|intern|sre|devops|programmer)\b", re.I)
PREFERRED_MARK_RE = re.compile(r"nice[\s\-]to[\s\-]have|good[\s\-]to[\s\-]have|preferred|bonus|\bis a plus\b|\(plus\)|desired", re.I)
REQUIRED_MARK_RE = re.compile(
    r"requirement|qualification|must[\s\-]have|what you need|what you.ll need|looking for|you have|"
    r"you bring|skills|who you are|eligibility", re.I)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.;!?])\s+")
OTHER_MARK_RE = re.compile(r"responsibilit|what you.ll do|about|benefit|perk|the role|overview|why join|culture", re.I)


def _jd_heading(line: str) -> str | None:
    if _BULLET_RE.match(line):
        return None
    text = line.strip(_HEADING_STRIP).replace("**", "").strip()
    if not text or len(text.split()) > 6 or len(text) > 60:
        return None
    if PREFERRED_MARK_RE.search(text):
        return "preferred"
    if REQUIRED_MARK_RE.search(text):
        return "required"
    if OTHER_MARK_RE.search(text):
        return "other"
    return None


def _extract_title(lines: list[str]) -> str | None:
    for line in lines:
        found = TITLE_LINE_RE.match(line)
        if found:
            return found.group(1).strip(_HEADING_STRIP).strip()
    for line in [item for item in lines if item.strip()][:5]:
        text = line.strip(_HEADING_STRIP).replace("**", "").strip()
        if len(text) <= 80 and ROLE_NOUN_RE.search(text) and not text.endswith("."):
            return text
    return None


def first_position(term: str, text: str) -> int | None:
    """Index of the first match of a skill term in text, or None."""
    starts = [m.start() for p in term_matcher(term) if p is not None for m in [p.search(text)] if m]
    return min(starts) if starts else None


def _skills_in(line: str, vocabulary: Iterable[str]) -> list[str]:
    found = [(pos, term) for term in vocabulary if (pos := first_position(term, line)) is not None]
    return [term for _, term in sorted(found)]


def _section_skills(lines: list[str], vocabulary: list[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {"required": [], "preferred": [], "other": []}
    section = "other"
    for line in lines:
        heading = _jd_heading(line)
        if heading:
            section = heading
            if len(line.split()) <= 3:
                continue
        for sentence in _SENTENCE_SPLIT_RE.split(line):
            bucket = "preferred" if PREFERRED_MARK_RE.search(sentence) else section
            found[bucket].extend(_skills_in(sentence, vocabulary))
    return found


def _unique(items: Iterable[str], exclude: Iterable[str] = ()) -> list[str]:
    skip = set(exclude)
    out: list[str] = []
    for item in items:
        if item not in skip and item not in out:
            out.append(item)
    return out


def extract_terms(jd_text: str) -> dict:
    """Heuristic parser: raw JD text -> {title, required, preferred, education, soft}."""
    lines = (jd_text or "").splitlines()
    vocabulary = [term for term in load_synonyms() if term not in SOFT_SKILLS]
    found = _section_skills(lines, vocabulary)
    has_required_section = any(_jd_heading(line) == "required" for line in lines)
    required = found["required"] + ([] if has_required_section else found["other"])
    preferred = found["preferred"] + (found["other"] if has_required_section else [])
    education = _unique(
        _BULLET_RE.sub("", line).strip() for line in lines if degree_level(line) is not None
    )
    soft = [term for term in SOFT_SKILLS if count_term(term, jd_text or "")]
    required = _unique(required)
    return {
        "title": _extract_title(lines),
        "required": required,
        "preferred": _unique(preferred, exclude=required),
        "education": education,
        "soft": soft,
    }
