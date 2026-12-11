"""Application records: add, update, list and the export rows.

Every status change writes an audit event whose details carry ``from`` and ``to``; an
update that leaves the status alone logs neither.
`analytics` reads those events as the status history (response and interview
dates), so the schema needs no extra columns.
"""

from __future__ import annotations

import sqlite3

from .. import audit, db, paths
from ..output import ValidationError
from . import dates, layout

ACTION_ADD = "app.add"
ACTION_UPDATE = "app.update"

# Expected next statuses. Anything else is saved with a warning, never blocked.
NORMAL_TRANSITIONS = {
    "to_apply": {"applied", "withdrawn"},
    "applied": {"viewed", "shortlisted", "interview", "rejected", "withdrawn"},
    "viewed": {"shortlisted", "interview", "rejected", "withdrawn"},
    "shortlisted": {"interview", "offer", "rejected", "withdrawn"},
    "interview": {"interview", "offer", "rejected", "withdrawn"},
    "offer": {"withdrawn", "rejected"},
    "rejected": set(),
    "withdrawn": set(),
}
# Statuses that mean the application was sent: moving a to-apply entry to one of
# these passes the fit gate (architecture.md section 9).
APPLIED_LIKE = tuple(status for status in layout.STATUSES if status not in ("to_apply", "withdrawn"))

_APP_SELECT = """
SELECT a.id, a.job_id, a.date_applied, a.channel, a.status, a.resume_id,
       a.follow_up_date, a.notes, a.override_reason, a.created_at, a.updated_at,
       j.company, j.title, j.location, j.exp_min, j.exp_max, j.salary_text,
       j.source, j.source_job_id, j.url
FROM applications a LEFT JOIN jobs j ON j.id = a.job_id
"""
_ORDER = " ORDER BY a.date_applied IS NULL, a.date_applied, a.id"


def transition_warning(old: str, new: str) -> str | None:
    """Explain an unusual status change, or None when it is expected."""
    if new in NORMAL_TRANSITIONS.get(old, set()):
        return None
    if old == new:
        return f"status is already {layout.STATUS_LABELS[new]}"
    return (
        f"unusual status change {layout.STATUS_LABELS[old]} -> "
        f"{layout.STATUS_LABELS[new]}; saved anyway"
    )


def require_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = db.get("jobs", job_id, conn=conn)
    if job is None:
        raise ValidationError(f"job {job_id} not found: add it first with 'job add'")
    return job


def active_application(conn: sqlite3.Connection, job_id: int) -> dict | None:
    rows = db.query(
        "SELECT * FROM applications WHERE job_id = ? AND status NOT IN (?, ?) ORDER BY id LIMIT 1",
        (job_id, *layout.CLOSED_STATUSES),
        conn=conn,
    )
    return rows[0] if rows else None


def _latest_band(conn: sqlite3.Connection, job_id: int) -> float | None:
    rows = db.query(
        "SELECT fit_band FROM assessments WHERE job_id = ? ORDER BY id DESC LIMIT 1",
        (job_id,),
        conn=conn,
    )
    return None if not rows or rows[0]["fit_band"] is None else float(rows[0]["fit_band"])


def fit_gate(conn: sqlite3.Connection, job_id: int, override_reason: str | None,
             *, require_assessment: bool = False) -> dict | None:
    """Enforce the section 9 fit gate: band >= fit_threshold or an override reason.

    Returns the latest assessment summary (None when the job was never assessed).
    With ``require_assessment`` an unassessed job also needs an override reason.
    """
    has_reason = bool((override_reason or "").strip())
    band = _latest_band(conn, job_id)
    if band is None:
        if require_assessment and not has_reason:
            raise ValidationError(
                f"job {job_id} has no fit assessment: run 'job assess {job_id}' first, "
                "or pass --override-reason with the user's reason for applying anyway",
                data={"fit_band": None, "job_id": job_id},
            )
        return None
    threshold = float(paths.load_config().get("fit_threshold") or 0)
    if band < threshold and not has_reason:
        raise ValidationError(
            f"job {job_id} has fit band {band:g}, below the fit threshold {threshold:g}: "
            "pass --override-reason to record why you are applying anyway",
            data={"fit_band": band, "fit_threshold": threshold},
        )
    return {"fit_band": band, "fit_threshold": threshold, "below_threshold": band < threshold}


def add_application(conn: sqlite3.Connection, values: dict) -> dict:
    """Create an application from CLI values; return {"application", "warnings"}.

    ``values`` keys: job_id, channel, status, date_applied, resume_id,
    follow_up_date, notes, override_reason.
    """
    job = require_job(conn, values["job_id"])
    if values.get("resume_id") is not None and db.get("resumes", values["resume_id"], conn=conn) is None:
        raise ValidationError(f"resume {values['resume_id']} not found")
    existing = active_application(conn, job["id"])
    if existing:
        raise ValidationError(
            f"job {job['id']} already has an active application ({existing['id']}, "
            f"{layout.STATUS_LABELS[existing['status']]}): use 'app update {existing['id']}'",
            data={"existing_id": existing["id"]},
        )
    status = values["status"]
    warnings = []
    gate = None if status == "to_apply" else fit_gate(conn, job["id"], values.get("override_reason"))
    if status != "to_apply" and gate is None:
        warnings.append(f"job {job['id']} has no fit assessment yet")
    row = _new_row(values)
    app_id = db.insert("applications", row, conn=conn)
    set_job_status(conn, job, status)
    audit.log(
        ACTION_ADD,
        f"application:{app_id}",
        approval="user",
        details={"application_id": app_id, "job_id": job["id"], "channel": row["channel"],
                 "from": None, "to": status, "override_reason": row.get("override_reason")},
        conn=conn,
    )
    return {"application": get_application(conn, app_id), "warnings": warnings, "fit": gate}


def _new_row(values: dict) -> dict:
    status = values["status"]
    date_applied = values.get("date_applied")
    if date_applied is None and status != "to_apply":
        date_applied = dates.today().isoformat()
    follow_up = values.get("follow_up_date")
    if follow_up is None and date_applied and status in layout.FOLLOW_UP_STATUSES:
        follow_up = dates.add_days(date_applied, dates.FOLLOW_UP_DAYS)
    return {
        "job_id": values["job_id"],
        "channel": values["channel"],
        "status": status,
        "date_applied": date_applied,
        "resume_id": values.get("resume_id"),
        "follow_up_date": follow_up,
        "notes": values.get("notes"),
        "override_reason": values.get("override_reason"),
    }


def set_job_status(conn: sqlite3.Connection, job: dict, app_status: str) -> None:
    """Mark the job applied; a to-apply entry only shortlists a new job."""
    if app_status == "to_apply":
        if job.get("status") == "new":
            db.update("jobs", job["id"], {"status": "shortlisted", "last_seen": db.utc_now()}, conn=conn)
        return
    if job.get("status") != "applied":
        db.update("jobs", job["id"], {"status": "applied", "last_seen": db.utc_now()}, conn=conn)


def get_application(conn: sqlite3.Connection, app_id: int) -> dict:
    rows = db.query(_APP_SELECT + " WHERE a.id = ?", (app_id,), conn=conn)
    if not rows:
        raise ValidationError(f"application {app_id} not found")
    return rows[0]


def _update_gate(conn: sqlite3.Connection, current: dict, updates: dict) -> dict | None:
    """Gate a to_apply -> applied-like move; an unassessed job needs an override reason."""
    if current["status"] != "to_apply" or updates.get("status") not in APPLIED_LIKE:
        return None
    if current["job_id"] is None:
        return None
    reason = updates.get("override_reason") or current.get("override_reason")
    return fit_gate(conn, current["job_id"], reason, require_assessment=True)


def update_application(conn: sqlite3.Connection, app_id: int, changes: dict) -> dict:
    """Apply status/notes/follow-up/override changes; return {"application", "warnings", "changes", "fit"}."""
    current = get_application(conn, app_id)
    updates = {key: value for key, value in changes.items() if value is not None}
    warnings = []
    new_status = updates.get("status")
    gate = _update_gate(conn, current, updates)
    if new_status is not None:
        warning = transition_warning(current["status"], new_status)
        if warning:
            warnings.append(warning)
        if current["status"] == "to_apply" and new_status != "to_apply":
            _fill_applied_dates(current, updates)
    if updates:
        db.update("applications", app_id, updates, conn=conn)
    if new_status is not None and new_status != "to_apply" and current["job_id"] is not None:
        set_job_status(conn, require_job(conn, current["job_id"]), new_status)
    status_changed = new_status is not None and new_status != current["status"]
    details = {"application_id": app_id, "job_id": current["job_id"], "fields": sorted(updates),
               "warnings": warnings}
    if status_changed:
        details.update({"from": current["status"], "to": new_status})
    if updates.get("override_reason"):
        details["override_reason"] = updates["override_reason"]
    audit.log(ACTION_UPDATE, f"application:{app_id}", approval="user", details=details, conn=conn)
    return {"application": get_application(conn, app_id), "warnings": warnings, "changes": updates,
            "fit": gate}


def _fill_applied_dates(current: dict, updates: dict) -> None:
    if not current["date_applied"]:
        updates["date_applied"] = dates.today().isoformat()
    applied_on = updates.get("date_applied") or current["date_applied"]
    if not current["follow_up_date"] and "follow_up_date" not in updates:
        if updates["status"] in layout.FOLLOW_UP_STATUSES:
            updates["follow_up_date"] = dates.add_days(applied_on, dates.FOLLOW_UP_DAYS)


def list_applications(conn: sqlite3.Connection, *, status: str | None = None, due: bool = False) -> list[dict]:
    """Applications with job details; ``due`` keeps follow-ups on or before today."""
    clauses, params = [], []
    if status:
        clauses.append("a.status = ?")
        params.append(status)
    if due:
        marks = ", ".join("?" for _ in layout.FOLLOW_UP_STATUSES)
        clauses.append(f"a.follow_up_date IS NOT NULL AND a.follow_up_date <= ? AND a.status IN ({marks})")
        params += [dates.today().isoformat(), *layout.FOLLOW_UP_STATUSES]
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    order = " ORDER BY a.follow_up_date, a.id" if due else _ORDER
    return db.query(_APP_SELECT + where + order, params, conn=conn)


def export_rows(conn: sqlite3.Connection) -> list[dict]:
    """All applications as tracker rows (display values), oldest first."""
    rows = []
    for index, app in enumerate(db.query(_APP_SELECT + _ORDER, conn=conn), start=1):
        rows.append({
            "num": index,
            "date_applied": app["date_applied"],
            "company": app["company"],
            "role": app["title"],
            "exp_asked": layout.format_exp(app["exp_min"], app["exp_max"]),
            "location": app["location"],
            "salary": app["salary_text"],
            "apply_via": layout.channel_label(app["channel"]),
            "status": layout.STATUS_LABELS.get(app["status"], app["status"]),
            "follow_up_date": app["follow_up_date"],
            "notes": app["notes"],
            "job_id": app["source_job_id"],
            "link": app["url"],
        })
    return rows
