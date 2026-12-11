"""`profile audit`: missing, conflicting and stale facts, plus the ai_inferred count.

REQUIRED_FACTS mirrors the "Facts each checklist item needs" table in
references/rubrics/profile-checklists.md (a test keeps the two in sync). A need is
either `a|b` (any one of these keys) or `prefix.*>=N` (at least N keys with that prefix).
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from . import extract
from .store import PROTECTED

REQUIRED_FACTS = (
    {"items": "N3,L2", "need": "identity.name", "why": "name for the resume file and headline"},
    {"items": "N7", "need": "contact.email", "why": "verified email on Naukri"},
    {"items": "N7", "need": "contact.phone", "why": "verified mobile on Naukri"},
    {"items": "L3", "need": "location.current_city", "why": "searchable location"},
    {"items": "N1,L6", "need": "skills.*>=5", "why": "key skills list (Naukri 12-16, LinkedIn 30-50)"},
    {"items": "N2,N9,L1,L5", "need": "experience.entries", "why": "titles, companies and dates"},
    {"items": "N3,L2", "need": "experience.current_title|experience.latest_title",
     "why": "role in the headline"},
    {"items": "N2,N3", "need": "experience.total_months", "why": "years of experience"},
    {"items": "N9,L12", "need": "education.entries", "why": "education rows on both profiles"},
    {"items": "L7,L8", "need": "links.linkedin", "why": "custom LinkedIn URL"},
    {"items": "L7,N10", "need": "links.github|links.portfolio", "why": "proof links for Featured and projects"},
    {"items": "N4", "need": "preferences.locations", "why": "Career Profile preferred locations"},
    {"items": "N4", "need": "preferences.work_mode", "why": "Career Profile job type"},
    {"items": "N5", "need": "notice.period", "why": "notice period (recruiters filter on it)"},
    {"items": "N6", "need": "compensation.current_ctc_lpa", "why": "current CTC in LPA", "region": "india"},
    {"items": "N6", "need": "compensation.expected_ctc_lpa", "why": "expected CTC in LPA", "region": "india"},
)
VOLATILE_PREFIXES = ("compensation.", "notice.", "preferences.", "location.", "experience.current_")
VOLATILE_DAYS, STABLE_DAYS = 90, 365
MONTHS_DRIFT = 3
NOT_COMPARED = ("skills.", "experience.total_months", "experience.entries")


def _satisfied(need: str, facts: dict[str, Any]) -> bool:
    if "*>=" in need:
        prefix, minimum = need.split("*>=")
        return sum(1 for key in facts if key.startswith(prefix)) >= int(minimum)
    return any(key in facts for key in need.split("|"))


def missing_facts(facts: dict[str, Any], region: str = "global") -> list[dict]:
    return [dict(item) for item in REQUIRED_FACTS
            if item.get("region", region) == region and not _satisfied(item["need"], facts)]


def _encode(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def resume_conflicts(rows: list[dict], resume_facts: dict[str, Any]) -> list[dict]:
    """Protected facts whose value differs from what the latest original resume says."""
    out = []
    for row in rows:
        key = row["key"]
        if row["provenance"] not in PROTECTED or key.startswith(NOT_COMPARED) or key not in resume_facts:
            continue
        if _encode(row["value"]) != _encode(resume_facts[key]):
            out.append({"key": key, "stored": row["value"], "stored_provenance": row["provenance"],
                        "resume": resume_facts[key], "kind": "resume_differs"})
    return out


def internal_conflicts(facts: dict[str, Any]) -> list[dict]:
    out = []
    total, relevant = facts.get("experience.total_months"), facts.get("experience.relevant_months")
    if isinstance(total, (int, float)) and isinstance(relevant, (int, float)) and relevant > total:
        out.append({"key": "experience.relevant_months", "kind": "inconsistent",
                    "detail": f"relevant experience ({relevant} months) exceeds total ({total} months)"})
    company = facts.get("experience.current_company")
    entries = facts.get("experience.entries") or []
    companies = {str(e.get("company") or "").lower() for e in entries if isinstance(e, dict)}
    if company and entries and str(company).lower() not in companies:
        out.append({"key": "experience.current_company", "kind": "inconsistent",
                    "detail": f"current company {company!r} is not in experience.entries"})
    return out


def _age_days(stamp: str | None, today: date) -> int | None:
    if not stamp:
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (today - moment.astimezone(timezone.utc).date()).days


def stale_facts(rows: list[dict], resume_facts: dict[str, Any], today: date) -> list[dict]:
    out = []
    for row in rows:
        limit = VOLATILE_DAYS if row["key"].startswith(VOLATILE_PREFIXES) else STABLE_DAYS
        age = _age_days(row.get("updated_at"), today)
        if age is not None and age > limit:
            out.append({"key": row["key"], "age_days": age, "limit_days": limit,
                        "detail": f"last updated {age} days ago (review every {limit} days)"})
    stored = next((r for r in rows if r["key"] == "experience.total_months"), None)
    fresh = resume_facts.get("experience.total_months")
    if stored and isinstance(fresh, int) and isinstance(stored["value"], (int, float)) \
            and abs(fresh - stored["value"]) > MONTHS_DRIFT:
        out.append({"key": "experience.total_months", "age_days": None, "limit_days": None,
                    "detail": f"stored {stored['value']} months, resume now gives {fresh}"})
    return out


def audit(rows: list[dict], *, resume_text: str | None, region: str, today: date | None = None) -> dict:
    """Build the audit report from fact rows (key, value, provenance, updated_at)."""
    today = today or datetime.now(timezone.utc).date()
    facts = {row["key"]: row["value"] for row in rows}
    resume_facts = extract.extract_facts(resume_text, today=today) if resume_text else {}
    inferred = [row["key"] for row in rows if row["provenance"] == "ai_inferred"]
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["provenance"]] = counts.get(row["provenance"], 0) + 1
    return {
        "facts_total": len(rows),
        "by_provenance": counts,
        "missing": missing_facts(facts, region),
        "conflicts": resume_conflicts(rows, resume_facts) + internal_conflicts(facts),
        "stale": stale_facts(rows, resume_facts, today),
        "ai_inferred": {"count": len(inferred), "keys": inferred},
    }
