"""Job-fit score (architecture.md section 12; rubric in references/rubrics/job-fit.md).

    fit_score = 0.55 jdmatch + 0.15 experience + 0.10 location + 0.10 salary + 0.10 notice

Each component is 0-100 and missing data scores 50.

    fit_band   = 1 + round(fit_score / 25, 1), clamped to 1-5
    confidence = 0.2 + 0.8 * fields_present / 7

The 7 expected fields: required skills, experience range, location, salary, JD length of
at least 600 characters, company and posted date.

Candidate facts come from ``candidate_facts`` as {key: {"value", "provenance"}}. The keys
are the canonical ones in profile/keys.py, which `profile import-resume` and
`profile import-extension` write; older spellings are read as fallbacks.
``compensation.expected_ctc_lpa`` is in lakh per annum and is converted to INR.
"""

from __future__ import annotations

import re
from typing import Any

from ..jobs import parse
from ..profile import keys
from ..profile.keys import TRUSTED
from . import jdmatch

WEIGHTS = {"jdmatch": 0.55, "experience": 0.15, "location": 0.10, "salary": 0.10, "notice": 0.10}
MISSING_SCORE = 50.0
MIN_JD_CHARS = 600
EXPECTED_FIELDS = ("required_skills", "experience_range", "location", "salary", "jd_length", "company", "posted_date")

# Kept as names for callers and tests; the canonical keys live in profile/keys.py.
EXPERIENCE_MONTH_KEYS = keys.EXPERIENCE_MONTH_READ_KEYS
EXPERIENCE_YEAR_KEYS = keys.EXPERIENCE_YEAR_READ_KEYS
LOCATION_KEYS = keys.LOCATION_READ_KEYS
PREFERRED_KEYS = keys.PREFERRED_READ_KEYS
REMOTE_KEYS = keys.WORK_MODE_READ_KEYS
RELOCATE_KEYS = keys.RELOCATE_READ_KEYS
SALARY_KEYS = keys.SALARY_LPA_READ_KEYS + keys.SALARY_READ_KEYS
CURRENCY_KEYS = keys.CURRENCY_READ_KEYS
NOTICE_KEYS = keys.NOTICE_READ_KEYS

UNDER_PENALTY_PER_YEAR = 30.0
OVER_PENALTY_PER_YEAR = 15.0
OVER_FLOOR = 20.0
SALARY_SHORTFALL_SLOPE = 200.0
NOTICE_PENALTY_PER_DAY = 1.5
RELOCATE_SCORE = 70.0
MISMATCH_SCORE = 20.0


# -------------------------------------------------------------------------- facts


def fact(facts: dict, keys: tuple[str, ...]) -> tuple[Any, str | None]:
    """(value, key) of the first present fact among ``keys``."""
    for key in keys:
        item = facts.get(key)
        if item is not None and item.get("value") not in (None, "", []):
            return item["value"], key
    return None, None


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    found = re.search(r"\d+(?:\.\d+)?", str(value or ""))
    return float(found.group()) if found else None


def candidate_years(facts: dict) -> tuple[float | None, str | None]:
    value, key = fact(facts, EXPERIENCE_MONTH_KEYS)
    if value is not None and _number(value) is not None:
        return round(_number(value) / 12, 2), key
    value, key = fact(facts, EXPERIENCE_YEAR_KEYS)
    return (_number(value), key) if value is not None else (None, None)


def _skill_name(key: str, value) -> str | None:
    """The display name of a skills.<slug> fact: value["name"] when present, else the slug."""
    if isinstance(value, dict) and str(value.get("name") or "").strip():
        return str(value["name"]).strip()
    if isinstance(value, str) and value.strip():
        return value.strip()
    return key.split(".", 1)[1].replace("_", " ")


def skill_facts(facts: dict) -> list[str]:
    """Skill names from trusted skills.* facts (or a skills list fact)."""
    names: list[str] = []
    for key, item in facts.items():
        if item.get("provenance") not in TRUSTED or item.get("value") in (False, None):
            continue
        if key == "skills" and isinstance(item["value"], list):
            names.extend(str(skill) for skill in item["value"])
        elif key.startswith(keys.SKILL_PREFIX) and key.count(".") == 1:
            names.append(_skill_name(key, item["value"]))
    return names


def resume_with_skills(resume_text: str | None, facts: dict) -> str:
    """Resume text plus profile skills the resume does not mention (counted as skills-list hits)."""
    text = resume_text or ""
    extra = [name for name in skill_facts(facts) if not jdmatch.count_term(name, text)]
    return text + ("\n\nSkills\n" + ", ".join(extra) if extra else "")


# --------------------------------------------------------------------- components


def _component(score: float | None, detail: str, source: str | None = None) -> dict:
    used = MISSING_SCORE if score is None else round(max(0.0, min(100.0, score)), 1)
    return {"score": None if score is None else used, "used": used, "detail": detail, "source": source}


def jdmatch_component(job: dict, resume_text: str | None, facts: dict) -> tuple[dict, dict]:
    terms = jdmatch.extract_terms(job.get("jd_text") or "")
    if job.get("title"):
        terms["title"] = job["title"]
    text = resume_with_skills(resume_text, facts)
    if not text.strip():
        return _component(None, "no resume or profile skills: scored 50"), {"matched": [], "missing": [], "terms": terms}
    result = jdmatch.score(text, terms)
    detail = "JD has no recognisable terms: scored 50" if result["score"] is None else (
        f"{len(result['matched'])} of {len(result['terms'])} JD terms found")
    return _component(result["score"], detail, "resume+profile"), {**result, "terms": terms}


def experience_component(job: dict, facts: dict) -> dict:
    years, key = candidate_years(facts)
    low, high = job.get("exp_min"), job.get("exp_max")
    if years is None or (low is None and high is None):
        return _component(None, "experience range or candidate experience unknown: scored 50", key)
    low = low or 0.0
    if years < low:
        score = 100 - UNDER_PENALTY_PER_YEAR * (low - years)
        detail = f"{years:g} years vs {low:g}+ asked: {low - years:g} short"
    elif high is not None and years > high:
        score = max(OVER_FLOOR, 100 - OVER_PENALTY_PER_YEAR * (years - high))
        detail = f"{years:g} years vs up to {high:g} asked: may be over-qualified"
    else:
        score, detail = 100.0, f"{years:g} years is inside the asked range"
    return _component(score, detail, f"db:candidate_facts/{key}")


# Tokens that name a country, a state or a work arrangement, never a city. They are
# dropped from the candidate's places so "Pune, India" does not match "Delhi, India".
NON_CITY_TOKENS = frozenset({
    "india", "usa", "us", "u.s.", "united states", "united states of america", "uk", "united kingdom",
    "canada", "germany", "singapore", "uae", "australia", "remote", "hybrid", "onsite", "on-site",
    "anywhere", "any", "work from home", "wfh", "pan india",
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat",
    "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh",
    "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "punjab", "rajasthan",
    "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal",
    "ka", "mh", "tn", "ts", "ap", "up", "dl", "hr", "wb", "gj",
    "california", "ca", "new york", "ny", "texas", "tx", "washington", "wa", "massachusetts", "ma",
})
CITY_ALIASES = {
    "bangalore": "bengaluru", "bombay": "mumbai", "gurgaon": "gurugram", "madras": "chennai",
    "calcutta": "kolkata", "poona": "pune", "trivandrum": "thiruvananthapuram", "new delhi": "delhi",
    "navi mumbai": "mumbai", "nyc": "new york city",
}


def _city(text: str) -> str:
    plain = re.sub(r"\s+", " ", re.sub(r"[^\w\s.\-]", " ", text.lower())).strip(" .-")
    return CITY_ALIASES.get(plain, plain)


def _places(value) -> list[str]:
    items = value if isinstance(value, list) else re.split(r"[,;/|()]", str(value or ""))
    places = [_city(str(item)) for item in items if str(item).strip()]
    return [place for place in places if place and place not in NON_CITY_TOKENS]


def _job_cities(job_location: str) -> str:
    """The job location as space-separated canonical city words, for whole-word matching."""
    parts = [_city(part) for part in re.split(r"[,;/|()]", job_location)]
    return " " + " ".join(part for part in parts if part) + " "


def _place_match(job_location: str, places: list[str]) -> str | None:
    haystack = _job_cities(job_location)
    return next((place for place in places
                 if re.search(rf"(?<![\w]){re.escape(place)}(?![\w])", haystack)), None)


def _remote_only(value) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").lower()
    return "remote" in text and not re.search(r"hybrid|office|onsite|on-site|any|flexible", text)


def location_component(job: dict, facts: dict) -> dict:
    if job.get("remote") == 1:
        return _component(100.0, "remote role", "db:jobs")
    current, key = fact(facts, LOCATION_KEYS)
    preferred, _ = fact(facts, PREFERRED_KEYS)
    places = _places(current) + _places(preferred)
    if not job.get("location") or not places:
        return _component(None, "job or candidate location unknown: scored 50", key)
    hit = _place_match(job["location"], places)
    if hit:
        return _component(100.0, f"job location matches {hit}", f"db:candidate_facts/{key}")
    relocate, _ = fact(facts, RELOCATE_KEYS)
    if relocate is True or str(relocate).strip().lower() in ("yes", "true"):
        return _component(RELOCATE_SCORE, "different city; candidate open to relocate", "db:candidate_facts")
    work_mode, _ = fact(facts, REMOTE_KEYS)
    detail = "different city" + ("; candidate prefers remote" if _remote_only(work_mode) else "")
    return _component(MISMATCH_SCORE, detail, f"db:candidate_facts/{key}")


_PLAIN_NUMBER_RE = re.compile(r"^\s*\d+(?:\.\d+)?\s*$")


def _lpa_amount(value) -> float | None:
    """An LPA fact (number, "18" or "18 LPA") as rupees a year."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) or _PLAIN_NUMBER_RE.match(str(value)):
        return float(value) * keys.LPA_IN_RUPEES
    parsed = parse.parse_salary_segment(str(value))
    return (parsed["salary_min"] or parsed["salary_max"]) if parsed else None


def expected_salary(facts: dict, job_currency: str | None) -> tuple[float | None, str | None, str | None]:
    """(annual amount, currency, fact key) from the expected-salary fact."""
    value, key = fact(facts, keys.SALARY_LPA_READ_KEYS)
    if value is not None:
        amount = _lpa_amount(value)
        return (amount, keys.LPA_CURRENCY, key) if amount else (None, None, key)
    value, key = fact(facts, keys.SALARY_READ_KEYS)
    if value is None:
        return None, None, None
    currency, _ = fact(facts, CURRENCY_KEYS)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), currency or job_currency, key
    parsed = parse.parse_salary_segment(str(value))
    if not parsed:
        return None, None, key
    amount = parsed["salary_min"] or parsed["salary_max"]
    return amount, parsed["currency"] or currency or job_currency, key


def salary_component(job: dict, facts: dict) -> dict:
    offered = job.get("salary_max") or job.get("salary_min")
    wanted, currency, key = expected_salary(facts, job.get("currency"))
    if not offered or not wanted:
        return _component(None, "salary or expectation unknown: scored 50", key)
    if job.get("currency") and currency and job["currency"] != currency:
        return _component(None, f"currencies differ ({job['currency']} vs {currency}): scored 50", key)
    if offered >= wanted:
        return _component(100.0, f"top of range {offered:,.0f} meets expectation {wanted:,.0f}", f"db:candidate_facts/{key}")
    shortfall = 1 - offered / wanted
    score = 100 - SALARY_SHORTFALL_SLOPE * shortfall
    return _component(score, f"top of range is {shortfall:.0%} below expectation", f"db:candidate_facts/{key}")


_IMMEDIATE_RE = re.compile(r"immediate|serving|0 days|no notice", re.I)
_NOTICE_UNIT_RE = re.compile(r"\d+\s*(day|week|month)", re.I)


def notice_days(value) -> float | None:
    """Notice in days from 30, "30", "30 days", "2 months", "6 weeks" or "immediate"."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and _IMMEDIATE_RE.search(value) and not _NOTICE_UNIT_RE.search(value):
        return 0.0
    number = _number(value)
    if number is None:
        return None
    text = str(value).lower()
    return number * (30 if "month" in text else 7 if "week" in text else 1)


def notice_component(job: dict, facts: dict) -> dict:
    required = parse.parse_notice_requirement(job.get("jd_text") or "")
    value, key = fact(facts, NOTICE_KEYS)
    days = notice_days(value) if value is not None else None
    if required is None or days is None:
        return _component(None, "notice requirement or candidate notice unknown: scored 50", key)
    if days <= required:
        return _component(100.0, f"notice {days:g} days within {required} asked", f"db:candidate_facts/{key}")
    score = 100 - NOTICE_PENALTY_PER_DAY * (days - required)
    return _component(score, f"notice {days:g} days vs {required} asked", f"db:candidate_facts/{key}")


# ---------------------------------------------------------------------- aggregate


def fit_band(score: float) -> float:
    return max(1.0, min(5.0, round(1 + round(score / 25, 1), 1)))


def present_fields(job: dict, terms: dict) -> dict[str, bool]:
    return {
        "required_skills": bool(terms.get("required")),
        "experience_range": job.get("exp_min") is not None or job.get("exp_max") is not None,
        "location": bool(job.get("location")) or job.get("remote") is not None,
        "salary": job.get("salary_min") is not None or job.get("salary_max") is not None,
        "jd_length": len(job.get("jd_text") or "") >= MIN_JD_CHARS,
        "company": bool(job.get("company")),
        "posted_date": bool(job.get("posted_at") or job.get("posted_text")),
    }


def confidence(fields: dict[str, bool]) -> float:
    return round(0.2 + 0.8 * sum(fields.values()) / len(EXPECTED_FIELDS), 3)


def _evidence(job: dict, components: dict, resume_id: int | None) -> list[dict]:
    evidence = [{"claim": f"{name}: {item['detail']}", "source": item["source"] or f"db:jobs/{job.get('id')}",
                 "quote": ""} for name, item in components.items()]
    if resume_id is not None:
        evidence[0]["source"] = f"db:resumes/{resume_id}"
    return evidence


def assess(job: dict, resume_text: str | None, facts: dict, *, resume_id: int | None = None) -> dict:
    """Score one job for the candidate; pure function (no I/O)."""
    jd_component, match = jdmatch_component(job, resume_text, facts)
    components = {
        "jdmatch": jd_component, "experience": experience_component(job, facts),
        "location": location_component(job, facts), "salary": salary_component(job, facts),
        "notice": notice_component(job, facts),
    }
    for name, item in components.items():
        item["weight"] = WEIGHTS[name]
    score = round(sum(item["used"] * item["weight"] for item in components.values()), 1)
    fields = present_fields(job, match["terms"])
    return {
        "fit_score": score, "fit_band": fit_band(score), "confidence": confidence(fields),
        "components": components, "fields_present": fields,
        "matched": match.get("matched", []), "missing": match.get("missing", []),
        "evidence": _evidence(job, components, resume_id),
    }
