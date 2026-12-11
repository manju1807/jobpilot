"""Fabrication check for tailored resumes (`resume tailor-check`).

Every claim in the tailored resume must be backed by the original resume or by a
trusted fact (`user_confirmed`, `resume_extracted`, `source_verified`; never
`ai_inferred`). Checked claim types: numbers and metrics, dates, skills, employers
and job titles. Anything else (rewording, reordering, removing) is allowed.
"""

from __future__ import annotations

import re
from ..scoring import jdmatch
from . import extract, sections

NUMBER_RE = re.compile(
    r"(?<![A-Za-z\d.\-/])(?P<cur>[$₹€£])?\s?(?P<num>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s?(?P<unit>%|percent\b|x\b|k\b|m\b|mn\b|bn\b|cr\b|crore\b|lakh\b|lpa\b))?(?![\d/])", re.I)
STRICT_UNITS = {"%", "x"}
UNIT_ALIASES = {"percent": "%", "crore": "cr", "mn": "m"}
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
CONTEXT_CHARS, STEM_CHARS = 30, 5
STOPWORDS = frozenset("""
the and for with from into over under than that this then those these was were are has have had
per our their its via using used use across within about after before more less by to of in on at
""".split())


def _norm_text(text: str) -> str:
    text = text.replace("**", "").replace("–", "-").replace("—", "-").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w+#./&\- ]", " ", text)).strip()


def _context(line: str, start: int, end: int) -> frozenset[str]:
    """Content-word stems within CONTEXT_CHARS of a number on the same line."""
    window = line[max(0, start - CONTEXT_CHARS): end + CONTEXT_CHARS]
    words = re.findall(r"[a-z][a-z+#.]{2,}", window.lower())
    return frozenset(word[:STEM_CHARS] for word in words if word not in STOPWORDS)


def _number_claims(text: str) -> list[tuple[float, str, str, frozenset[str]]]:
    """(value, unit, raw, context) for every number that is not part of a date."""
    claims = []
    for line in text.splitlines():
        stripped = sections.DATE_RANGE_RE.sub(lambda m: " " * len(m.group(0)), line)
        stripped = sections.SINGLE_DATE_RE.sub(
            lambda m: " " * len(m.group(0)) if _is_date_token(m.group(0)) else m.group(0), stripped)
        for found in NUMBER_RE.finditer(stripped):
            raw_num = found.group("num").replace(",", "")
            if _YEAR_RE.match(raw_num) and not found.group("unit") and not found.group("cur"):
                continue
            try:
                value = float(raw_num)
            except ValueError:
                continue
            unit = (found.group("unit") or "").lower()
            claims.append((value, UNIT_ALIASES.get(unit, unit), found.group(0).strip(),
                           _context(stripped, found.start(), found.end())))
    return claims


def _is_date_token(token: str) -> bool:
    return sections.parse_date(token) is not None


def _date_claims(text: str) -> set[tuple[int, int | None]]:
    found = set()
    for match in sections.SINGLE_DATE_RE.finditer(text):
        token = match.group(0)
        parsed = sections.parse_date(token)
        if parsed is None:
            continue
        year_only = sections.date_style(token) == "year"
        found.add((parsed.year, None if year_only else parsed.month))
    return found


def _number_supported(claim: tuple, known: list[tuple], *, need_context: bool) -> bool:
    value, unit, _, context = claim
    for k_value, k_unit, _, k_context in known:
        if abs(k_value - value) > 1e-9:
            continue
        if (unit in STRICT_UNITS or k_unit in STRICT_UNITS) and unit != k_unit:
            continue
        if not need_context or context & k_context:
            return True
    return False


def _date_supported(claim: tuple[int, int | None], known: set[tuple[int, int | None]]) -> bool:
    year, month = claim
    if month is None:
        return any(k_year == year for k_year, _ in known)
    return (year, month) in known


def _line_of(text: str, needle: str) -> str:
    for line in text.splitlines():
        if needle.lower() in line.lower():
            return line.strip()
    return ""


def check_claims(original: str, tailored: str, facts: list[dict] | None = None) -> dict:
    """Return {ok, unsupported_claims, checked} for a tailored resume."""
    trusted = [f for f in facts or [] if f.get("provenance") in ("user_confirmed", "resume_extracted",
                                                                   "source_verified")]
    facts_text = "\n".join(_fact_text(f) for f in trusted)
    corpus = original + "\n" + facts_text
    claims: list[dict] = []
    claims += _check_numbers(tailored, original, facts_text)
    claims += _check_dates(tailored, corpus)
    claims += _check_skills(tailored, original, trusted)
    claims += _check_entries(tailored, corpus)
    checked = {kind: sum(1 for c in claims if c["type"] == kind)
               for kind in ("number", "date", "skill", "employer", "title")}
    return {"ok": not claims, "unsupported_claims": claims, "unsupported_counts": checked,
            "facts_used": len(trusted)}


def _fact_text(fact: dict) -> str:
    value = fact.get("value")
    if isinstance(value, dict):
        return " ".join(str(v) for v in value.values())
    if isinstance(value, list):
        return "\n".join(_fact_text({"value": item}) for item in value)
    return "" if value is None else str(value)


def _check_numbers(tailored: str, original: str, facts_text: str) -> list[dict]:
    """Numbers need the same value (and %/x unit) as the original resume, near a shared
    content word; numbers stored in trusted facts only need the same value."""
    from_resume = _number_claims(original)
    from_facts = _number_claims(facts_text)
    out, seen = [], set()
    for claim in _number_claims(tailored):
        key = (claim[0], claim[1], claim[3])
        if key in seen or _number_supported(claim, from_resume, need_context=True) \
                or _number_supported(claim, from_facts, need_context=False):
            continue
        seen.add(key)
        out.append({"type": "number", "claim": claim[2], "line": _line_of(tailored, claim[2]),
                    "reason": "number or metric not in the original resume or confirmed facts"})
    return out


def _check_dates(tailored: str, corpus: str) -> list[dict]:
    known = _date_claims(corpus)
    out = []
    for match in sections.SINGLE_DATE_RE.finditer(tailored):
        token = match.group(0)
        parsed = sections.parse_date(token)
        if parsed is None:
            continue
        claim = (parsed.year, None if sections.date_style(token) == "year" else parsed.month)
        if not _date_supported(claim, known) and token not in [c["claim"] for c in out]:
            out.append({"type": "date", "claim": token.strip(), "line": _line_of(tailored, token),
                        "reason": "date not in the original resume or confirmed facts"})
    return out


def _check_skills(tailored: str, original: str, trusted: list[dict]) -> list[dict]:
    have = set(extract.skills_in(original))
    have |= {jdmatch.canonical(str(f["value"].get("name"))) for f in trusted
             if f["key"].startswith("skills.") and isinstance(f.get("value"), dict) and f["value"].get("name")}
    have |= {jdmatch.canonical(str(f["value"])) for f in trusted
             if f["key"].startswith("skills.") and isinstance(f.get("value"), str)}
    out = []
    for term in extract.skills_in(tailored):
        if term in have or term in jdmatch.SOFT_SKILLS:
            continue
        position = jdmatch.first_position(term, tailored)
        snippet = tailored[position: position + 40].split("\n")[0] if position is not None else term
        out.append({"type": "skill", "claim": term, "line": _line_of(tailored, snippet.split(",")[0]),
                    "reason": "skill not in the original resume or confirmed skills facts"})
    return out


def _check_entries(tailored: str, corpus: str) -> list[dict]:
    haystack = _norm_text(corpus)
    out = []
    for entry in sections.experience_entries(sections.parse(tailored)):
        header = " | ".join(entry.header)
        for kind, value in (("employer", entry.company), ("title", entry.title)):
            if value and _norm_text(value) not in haystack:
                out.append({"type": kind, "claim": value, "line": header,
                            "reason": f"{kind} not in the original resume or confirmed facts"})
    return out


def summarise(result: dict) -> str:
    """Human text for a tailor-check result."""
    if result["ok"]:
        return "tailor-check: no unsupported claims found."
    lines = [f"tailor-check: {len(result['unsupported_claims'])} unsupported claim(s):"]
    for claim in result["unsupported_claims"]:
        lines.append(f"- [{claim['type']}] {claim['claim']}: {claim['reason']}")
        if claim.get("line"):
            lines.append(f"    in: {claim['line']}")
    return "\n".join(lines)

