"""Public ATS job-board feeds: Greenhouse, Lever and Ashby (no login, read-only).

Endpoints (see references/boards/<board>.md):

* Greenhouse: https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true
* Lever:      https://api.lever.co/v0/postings/{company}?mode=json
* Ashby:      https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true

Each adapter turns the board's JSON into job values for `intake.finish_values`.
One request per board; JobPilot never follows links from the feed.
"""

from __future__ import annotations

import re
import urllib.parse
from datetime import datetime, timezone

from ..output import UsageError, ValidationError
from . import intake, parse

BOARD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,99}$")
ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true",
}
FEEDS = tuple(ENDPOINTS)
INTERVALS = (("hour", "hour"), ("day", "day"), ("week", "week"), ("month", "month"), ("year", "year"),
             ("annum", "year"))


def feed_url(kind: str, board: str) -> str:
    if kind not in ENDPOINTS:
        raise UsageError(f"unknown feed {kind!r}: use one of {', '.join(FEEDS)}")
    if not BOARD_RE.match(board or ""):
        raise UsageError(f"invalid board name {board!r}: letters, digits, '.', '_' and '-' only")
    return ENDPOINTS[kind].format(board=urllib.parse.quote(board, safe=""))


def _annual(amount, interval: str | None) -> float | None:
    if amount is None:
        return None
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None
    text = (interval or "year").lower()
    period = next((name for key, name in INTERVALS if key in text), "year")
    return round(value * parse.PERIOD_FACTORS[period], 2)


def _ms_to_iso(value) -> str | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date().isoformat()


def _date_part(value) -> str | None:
    return value[:10] if isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value) else None


def _with_text_fields(values: dict, text: str) -> dict:
    """Fill experience, remote and salary from the JD text where the feed is silent."""
    exp_min, exp_max = parse.parse_experience(text)
    values = {**values, "exp_min": exp_min, "exp_max": exp_max}
    if values.get("remote") is None:
        values["remote"] = parse.parse_remote(text, values.get("location"))
    if values.get("salary_min") is None and values.get("salary_max") is None:
        salary = parse.parse_salary(text)
        for key in ("salary_text", "salary_min", "salary_max", "currency"):
            values[key] = salary[key]
    return values


# ---------------------------------------------------------------------- greenhouse


def normalise_greenhouse(payload: dict, board: str, company: str | None) -> list[dict]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise ValidationError("Greenhouse response has no 'jobs' list")
    out = []
    for job in jobs:
        text = parse.html_to_text(parse.unescape_html(job.get("content") or ""))
        updated = job.get("first_published") or job.get("updated_at")
        values = {
            "source": "greenhouse", "source_job_id": job.get("id"), "url": job.get("absolute_url"),
            "company": company or job.get("company_name") or board, "title": job.get("title"),
            "location": (job.get("location") or {}).get("name"),
            "posted_text": f"{'published' if job.get('first_published') else 'updated'} {updated}" if updated else None,
            "posted_at": _date_part(updated),
        }
        out.append(intake.finish_values(_with_text_fields(values, text), text))
    return out


# --------------------------------------------------------------------------- lever


def _lever_text(job: dict) -> str:
    parts = [job.get("descriptionPlain") or parse.html_to_text(job.get("description") or "")]
    for item in job.get("lists") or []:
        parts.append(f"{item.get('text', '')}\n{parse.html_to_text(item.get('content') or '')}")
    parts.append(job.get("additionalPlain") or "")
    return parse.tidy_text("\n\n".join(part for part in parts if part))


def _lever_remote(job: dict) -> int | None:
    kind = (job.get("workplaceType") or "").lower()
    return {"remote": 1, "on-site": 0, "hybrid": 0}.get(kind)


def normalise_lever(payload: list, board: str, company: str | None) -> list[dict]:
    if not isinstance(payload, list):
        raise ValidationError("Lever response is not a list of postings")
    out = []
    for job in payload:
        text = _lever_text(job)
        pay = job.get("salaryRange") or {}
        categories = job.get("categories") or {}
        values = {
            "source": "lever", "source_job_id": job.get("id"), "url": job.get("hostedUrl"),
            "company": company or board, "title": job.get("text"), "location": categories.get("location"),
            "remote": _lever_remote(job), "salary_min": _annual(pay.get("min"), pay.get("interval")),
            "salary_max": _annual(pay.get("max"), pay.get("interval")), "currency": pay.get("currency"),
            "salary_text": job.get("salaryDescriptionPlain") or None,
            "posted_at": _ms_to_iso(job.get("createdAt")),
        }
        values["posted_text"] = f"created {values['posted_at']}" if values["posted_at"] else None
        out.append(intake.finish_values(_with_text_fields(values, text), text))
    return out


# --------------------------------------------------------------------------- ashby


def _ashby_salary(job: dict) -> dict:
    compensation = job.get("compensation") or {}
    for part in compensation.get("summaryComponents") or []:
        if (part.get("compensationType") or "").lower() == "salary":
            return {
                "salary_min": _annual(part.get("minValue"), part.get("interval")),
                "salary_max": _annual(part.get("maxValue"), part.get("interval")),
                "currency": part.get("currencyCode"),
                "salary_text": compensation.get("compensationTierSummary"),
            }
    return {}


def _ashby_remote(job: dict) -> int | None:
    kind = (job.get("workplaceType") or "").lower()
    if kind:
        return 1 if kind == "remote" else 0
    return 1 if job.get("isRemote") is True else None


def normalise_ashby(payload: dict, board: str, company: str | None) -> list[dict]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise ValidationError("Ashby response has no 'jobs' list")
    out = []
    for job in jobs:
        if job.get("isListed") is False:
            continue
        text = job.get("descriptionPlain") or parse.html_to_text(job.get("descriptionHtml") or "")
        values = {
            "source": "ashby", "source_job_id": job.get("id") or job.get("jobUrl"), "url": job.get("jobUrl"),
            "company": company or board, "title": job.get("title"), "location": job.get("location"),
            "remote": _ashby_remote(job), **_ashby_salary(job),
            "posted_at": _date_part(job.get("publishedAt")),
            "posted_text": f"published {job.get('publishedAt')}" if job.get("publishedAt") else None,
        }
        out.append(intake.finish_values(_with_text_fields(values, parse.tidy_text(text)), parse.tidy_text(text)))
    return out


NORMALISERS = {"greenhouse": normalise_greenhouse, "lever": normalise_lever, "ashby": normalise_ashby}


# -------------------------------------------------------------------------- select


def matches(job: dict, keywords: list[str]) -> bool:
    haystack = f"{job.get('title') or ''} {job.get('location') or ''}".lower()
    return not keywords or any(word in haystack for word in keywords)


def load_feed(kind: str, board: str, *, keyword: str | None = None, limit: int | None = None,
              company: str | None = None) -> dict:
    """Fetch one board and return {url, total, jobs} after the keyword filter and limit."""
    url = feed_url(kind, board)
    jobs = [job for job in NORMALISERS[kind](intake.fetch_json(url), board, company) if job.get("title")]
    keywords = [word.strip().lower() for word in (keyword or "").split(",") if word.strip()]
    selected = [job for job in jobs if matches(job, keywords)]
    return {"url": url, "total": len(jobs), "matched": len(selected), "jobs": selected[:limit] if limit else selected}
