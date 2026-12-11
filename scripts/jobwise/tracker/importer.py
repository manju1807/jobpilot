"""Import tracker rows (xlsx or csv) into jobs and applications, idempotently.

For each row the job is found by source job id, then link, then company + role;
a missing job is created. The job's latest application is then updated with the
row's non-blank values, or created. Blank cells never erase stored data, so
re-importing the same file changes nothing.
"""

from __future__ import annotations

import sqlite3

from .. import audit, db
from ..jobs.intake import match_key
from ..output import ValidationError
from . import dates, layout
from .store import ACTION_UPDATE

ACTION_IMPORT = "app.import"
APP_FIELDS = ("date_applied", "channel", "status", "follow_up_date", "notes")
JOB_FILL_FIELDS = (
    "company", "title", "location", "exp_min", "exp_max", "salary_text", "url", "source_job_id",
)


def parse_row(raw: dict) -> dict:
    """Convert a display row into stored values; raises ValueError/ValidationError."""
    text = {key: layout.clean_text(raw.get(key)) for key in layout.KEYS}
    date_applied = dates.parse_date(raw.get("date_applied"), field="Date Applied")
    status = layout.status_from_text(text["status"])
    exp_min, exp_max = layout.parse_exp(text["exp_asked"])
    return {
        "date_applied": date_applied,
        "status": status,  # None when blank: never overwrites a stored status
        "new_status": status or ("applied" if date_applied else "to_apply"),
        "follow_up_date": dates.parse_date(raw.get("follow_up_date"), field="Follow-up Date"),
        "channel": layout.channel_from_text(text["apply_via"]),
        "notes": text["notes"],
        "company": text["company"],
        "title": text["role"],
        "location": text["location"],
        "exp_min": exp_min,
        "exp_max": exp_max,
        "salary_text": text["salary"],
        "url": layout.safe_link(text["link"]),  # display text such as "Open job" is not a URL
        "source_job_id": text["job_id"],
        "source": layout.source_for(text["apply_via"], text["link"]),
    }


def find_job(conn: sqlite3.Connection, row: dict) -> dict | None:
    """Match by source job id, then URL, then company + title."""
    if row["source_job_id"]:
        found = db.query(
            "SELECT * FROM jobs WHERE source_job_id = ? ORDER BY id LIMIT 1",
            (row["source_job_id"],), conn=conn,
        )
        if found:
            return found[0]
    if row["url"]:
        found = db.query(
            "SELECT * FROM jobs WHERE rtrim(url, '/') = ? ORDER BY id LIMIT 1",
            (row["url"].rstrip("/"),), conn=conn,
        )
        if found:
            return found[0]
    if row["company"]:
        found = db.query(
            "SELECT * FROM jobs WHERE lower(trim(company)) = ? "
            "AND lower(trim(coalesce(title, ''))) = ? ORDER BY id LIMIT 1",
            (row["company"].lower(), (row["title"] or "").lower()), conn=conn,
        )
        if found:
            return found[0]
    return None


def _create_job(conn: sqlite3.Connection, row: dict) -> int:
    now = db.utc_now()
    values = {key: row[key] for key in JOB_FILL_FIELDS}
    status = "shortlisted" if row["new_status"] == "to_apply" else "applied"
    key = match_key(row["company"], row["title"], row["location"])
    return db.insert(
        "jobs",
        {**values, "source": row["source"], "status": status, "dedup_key": key,
         "first_seen": now, "last_seen": now},
        conn=conn,
    )


def _fill_job(conn: sqlite3.Connection, job: dict, row: dict) -> bool:
    fills = {key: row[key] for key in JOB_FILL_FIELDS if row[key] is not None and job.get(key) is None}
    if row["new_status"] != "to_apply" and job.get("status") in ("new", "shortlisted"):
        fills["status"] = "applied"
    if fills:
        db.update("jobs", job["id"], fills, conn=conn)
    return bool(fills)


def _app_changes(app: dict, row: dict) -> dict:
    return {
        key: row[key]
        for key in APP_FIELDS
        if row[key] is not None and row[key] != app.get(key)
    }


def import_row(conn: sqlite3.Connection, row: dict) -> str:
    """Store one parsed row; return "created", "updated" or "unchanged"."""
    job = find_job(conn, row)
    if job is None:
        job_id = _create_job(conn, row)
        job_changed = True
    else:
        job_id = job["id"]
        job_changed = _fill_job(conn, job, row)
    apps = db.query(
        "SELECT * FROM applications WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,), conn=conn
    )
    if not apps:
        values = {key: row[key] for key in APP_FIELDS}
        db.insert("applications", {**values, "job_id": job_id, "status": row["new_status"]}, conn=conn)
        return "created"
    app = apps[0]
    changes = _app_changes(app, row)
    if changes:
        db.update("applications", app["id"], changes, conn=conn)
        if "status" in changes:
            audit.log(
                ACTION_UPDATE, f"application:{app['id']}", approval="user",
                details={"application_id": app["id"], "job_id": job_id, "from": app["status"],
                         "to": changes["status"], "fields": sorted(changes), "via": "import"},
                conn=conn,
            )
    return "updated" if changes or job_changed else "unchanged"


def import_rows(conn: sqlite3.Connection, rows: list[dict], source: str) -> dict:
    """Import parsed sheet rows; return counts plus skipped-row reasons."""
    counts = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    skipped = []
    for raw in rows:
        line = raw.get("_row")
        try:
            row = parse_row(raw)
        except (ValueError, ValidationError) as exc:
            skipped.append({"row": line, "reason": getattr(exc, "message", str(exc))})
            continue
        if not (row["company"] or row["url"] or row["source_job_id"]):
            skipped.append({"row": line, "reason": "no Company, Link or Job ID"})
            continue
        counts[import_row(conn, row)] += 1
    counts["skipped"] = len(skipped)
    audit.log(
        ACTION_IMPORT, source, approval="user",
        details={**counts, "skipped_rows": skipped[:50]}, conn=conn,
    )
    return {**counts, "skipped_rows": skipped, "file": source}
