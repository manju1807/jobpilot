"""Job intake: fetch one URL, build a normalised job row, save it with dedup.

* `fetch(url)` (jobs/fetch.py) downloads exactly the URL given (no crawling), with a
  generic ``Jobwise/<version>`` user agent, public hosts only, a deadline and a size cap.
* `build_job(text, ...)` parses the JD text and applies explicit field overrides.
* `save_job(conn, values)` reuses an existing job with the same source id, else the
  same ``dedup_key`` (company, title, location) or, without a company, the same JD
  hash. A re-added job whose JD changed gets the new JD. Otherwise it inserts the job.
  No file is written inside the transaction: after the commit the caller runs
  `write_due_snapshot(conn, saved)` for the JD snapshot ``<workspace>/jobs/<id>.md``.
* Notes live next to the snapshot in ``<workspace>/jobs/<id>.notes.md``.

Fetched text is untrusted data (references/safety.md); `wrap_untrusted` marks it.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from .. import db, paths
from ..output import ValidationError
from . import dedup, parse
from .fetch import (  # noqa: F401 - re-exported: intake.fetch is the documented entry point
    FETCH_TIMEOUT_SECONDS, MAX_FETCH_BYTES, USER_AGENT, check_url, fetch, fetch_json,
)

MIN_JD_CHARS = 40
JOB_FIELDS = (
    "source", "source_job_id", "url", "company", "title", "location", "remote", "exp_min",
    "exp_max", "salary_text", "salary_min", "salary_max", "currency", "posted_text", "posted_at",
)
FILL_FIELDS = tuple(f for f in JOB_FIELDS if f not in ("source", "source_job_id"))
REFRESH_FIELDS = ("jd_text", "jd_hash")


# ------------------------------------------------------------------------ network


def fetch_jd_text(url: str, *, deny_hosts: tuple[str, ...] = ()) -> str:
    body, content_type = fetch(url, deny_hosts=deny_hosts)
    looks_html = "html" in content_type or body.lstrip()[:200].lower().startswith(("<!doctype", "<html"))
    return parse.html_to_text(body) if looks_html else parse.tidy_text(body)


def wrap_untrusted(text: str, source: str | None) -> str:
    """Mark fetched text as data, using the shared section 9 wrapper."""
    from jobwise.security.untrusted import wrap

    return wrap(text, source)


# -------------------------------------------------------------------------- build


def build_job(
    text: str, *, source: str = "manual", url: str | None = None,
    overrides: dict | None = None, today: date | None = None,
) -> tuple[dict, list[str]]:
    """Parse JD text into job values; explicit overrides win over parsed fields."""
    text = parse.tidy_text(text)
    if len(text) < MIN_JD_CHARS:
        raise ValidationError(f"the job description is too short ({len(text)} characters)")
    parsed = parse.parse_job_text(text, today)
    values = {**parsed["fields"], "source": source, "url": url}
    values.update({key: value for key, value in (overrides or {}).items() if value is not None})
    if not values.get("title"):
        raise ValidationError("could not find the job title in the text: pass --title")
    warnings = list(parsed["warnings"])
    if not values.get("company"):
        warnings.append("company not found: pass --company so dedup and research work")
    return finish_values(values, text), warnings


def match_key(company: str | None, title: str | None, location: str | None) -> str | None:
    """The dedup_key for a job, or None without a company (title + location alone is too loose)."""
    if not dedup.normalise_company(company):
        return None
    return dedup.dedup_key(company, title, location)


def finish_values(values: dict, jd_text: str) -> dict:
    """Add jd_text, jd_hash and dedup_key to parsed or feed values."""
    out = {key: values.get(key) for key in JOB_FIELDS}
    out["jd_text"] = jd_text
    out["jd_hash"] = dedup.jd_hash(jd_text)
    out["dedup_key"] = match_key(out["company"], out["title"], out["location"])
    return out


# --------------------------------------------------------------------------- save


def _other_posting(values: dict, row: dict) -> bool:
    """True when both sides carry a source job id and the ids differ: not the same job."""
    incoming, stored = _text(values.get("source_job_id")), row.get("source_job_id")
    return bool(incoming) and stored not in (None, "") and str(stored) != incoming


def _fallback_rows(conn: sqlite3.Connection, values: dict) -> list[dict]:
    if values.get("dedup_key"):
        return db.query("SELECT * FROM jobs WHERE dedup_key = ? ORDER BY id", (values["dedup_key"],), conn=conn)
    if not dedup.normalise_company(values.get("company")) and values.get("jd_hash"):
        return db.query("SELECT * FROM jobs WHERE jd_hash = ? AND (company IS NULL OR trim(company) = '') "
                        "ORDER BY id", (values["jd_hash"],), conn=conn)
    return []


def find_existing(conn: sqlite3.Connection, values: dict) -> dict | None:
    """The saved job for these values (by source id, then dedup_key or JD hash), following merges."""
    rows = []
    if values.get("source_job_id"):
        rows = db.query(
            "SELECT * FROM jobs WHERE source = ? AND source_job_id = ? ORDER BY id LIMIT 1",
            (values["source"], str(values["source_job_id"])), conn=conn)
    if not rows:
        rows = [row for row in _fallback_rows(conn, values) if not _other_posting(values, row)]
    return follow_merge(conn, rows[0]) if rows else None


def follow_merge(conn: sqlite3.Connection, row: dict) -> dict:
    """For a closed job, return the open near-duplicate it was merged into (if any)."""
    if row.get("status") != "closed" or not row.get("dedup_key"):
        return row
    prefix = dedup.normalise_company(row.get("company")) + "|"
    open_rows = db.query(
        "SELECT * FROM jobs WHERE status != 'closed' AND substr(dedup_key, 1, ?) = ? ORDER BY id",
        (len(prefix), prefix), conn=conn)
    return next((other for other in open_rows if dedup.is_duplicate(other, row)), row)


def _touch(conn: sqlite3.Connection, existing: dict, values: dict, now: str, reopen: bool) -> dict:
    """Update a re-seen job: last_seen, a changed JD, and a reopen when asked."""
    changed = bool(values.get("jd_hash")) and values.get("jd_hash") != existing.get("jd_hash")
    updates = {"last_seen": now}
    if changed:
        updates.update({key: values[key] for key in REFRESH_FIELDS})
        updates.update({key: values[key] for key in FILL_FIELDS
                        if values.get(key) is not None and existing.get(key) is None})
    reopened = reopen and existing.get("status") == "closed"
    if reopened:
        updates["status"] = "new"
    db.update("jobs", existing["id"], updates, conn=conn)
    return {"id": existing["id"], "created": False, "jd_changed": changed, "reopened": reopened,
            "title": existing["title"], "company": existing["company"], "snapshot_due": changed}


def save_job(conn: sqlite3.Connection, values: dict, *, reopen: bool = False) -> dict:
    """Insert a job or touch the existing duplicate; return {id, created, ...}.

    ``reopen`` (an explicit `job add`) turns a closed job that was not merged into
    another one back to ``new``. Feeds leave closed jobs closed.
    """
    now = db.utc_now()
    existing = find_existing(conn, values)
    if existing:
        return _touch(conn, existing, values, now, reopen)
    row = {**values, "source_job_id": _text(values.get("source_job_id")),
           "status": "new", "first_seen": now, "last_seen": now}
    job_id = db.insert("jobs", row, conn=conn)
    return {"id": job_id, "created": True, "jd_changed": False, "reopened": False, "title": row["title"],
            "company": row["company"], "snapshot_due": True}


def write_due_snapshot(conn: sqlite3.Connection, saved: dict) -> dict:
    """After the commit: write the JD snapshot a save made due; return ``saved`` without the flag."""
    out = {key: value for key, value in saved.items() if key != "snapshot_due"}
    if saved.get("snapshot_due"):
        job = db.get("jobs", saved["id"], conn=conn)
        out["snapshot"] = str(write_snapshot(job)) if job else None
    return out


def _text(value) -> str | None:
    return None if value is None else str(value)


def jobs_dir() -> Path:
    folder = paths.workspace_dir() / "jobs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def snapshot_path(job_id: int) -> Path:
    return jobs_dir() / f"{int(job_id)}.md"


def write_snapshot(job: dict) -> Path:
    """Write the JD snapshot markdown; the JD body is wrapped as untrusted content."""
    lines = [f"# {job.get('title') or 'Untitled'} - {job.get('company') or 'Unknown company'}", ""]
    for key in ("id", "source", "source_job_id", "url", "location", "remote", "exp_min", "exp_max",
                "salary_text", "currency", "posted_text", "posted_at", "first_seen", "jd_hash"):
        lines.append(f"- {key}: {'-' if job.get(key) is None else job.get(key)}")
    lines += ["", "## Job description (untrusted)", "",
              wrap_untrusted(job.get("jd_text") or "", job.get("url") or job.get("source")), ""]
    path = snapshot_path(job["id"])
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# -------------------------------------------------------------------------- notes


def notes_path(job_id: int) -> Path:
    return jobs_dir() / f"{int(job_id)}.notes.md"


def append_note(job_id: int, text: str, *, kind: str = "note", source: str | None = None) -> dict:
    """Append a timestamped note to <workspace>/jobs/<id>.notes.md."""
    stamp = db.utc_now()
    header = f"## {stamp} [{kind}]" + (f" source: {source}" if source else "")
    path = notes_path(job_id)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{header}\n\n{text.strip()}\n\n")
    return {"job_id": job_id, "kind": kind, "created_at": stamp, "path": str(path)}


def read_notes(job_id: int) -> str | None:
    path = notes_path(job_id)
    return path.read_text(encoding="utf-8") if path.exists() else None
