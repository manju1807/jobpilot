"""Autopilot batches: propose, approve, work through and close a batch of applications.

A batch moves ``proposed`` -> ``approved`` -> ``done`` (or ``cancelled``). Its items
move ``queued`` -> ``in_progress`` -> ``submitted`` | ``parked`` | ``skipped`` | ``failed``.

Only jobs that pass every gate enter a batch: a fit band at or above ``fit_threshold``
(no overrides in Autopilot), scam risk ``low``, no application already in the tracker,
an apply URL on the company's own site, an applicant-tracking system, or a LinkedIn or
Naukri job page (no other job board), a resume file on disk, and room under today's cap
for that board (``ats``, ``linkedin`` or ``naukri``).

``approve`` needs the user's typed "yes, apply batch N" (see ``session.consume_approval``).
State files for the guard are written only after the database commit (``session.py``).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import audit, db, paths
from ..domains import registrable_domain
from ..jobs.dedup import normalise_company
from ..output import ValidationError
from ..security import autopilot_gate as gate
from ..tracker import store
from . import criteria, session

DEFAULT_HOURS = 8
MAX_HOURS = 12
ACTOR = "skill:autopilot"
OPEN_STATUSES = ("proposed", "approved")
FINISH_RESULTS = ("submitted", "parked", "skipped", "failed")
# Results that leave a to-apply row in the tracker for the user to finish by hand.
NEEDS_USER = ("parked", "failed")
UPLOADABLE = (".pdf", ".docx", ".doc")
# Job boards Autopilot applies on (their own Easy Apply / Apply flow), when the user's
# criteria name them (``autopilot setup --board``).
BOARD_SUFFIXES = {"linkedin": "linkedin.com", "naukri": "naukri.com"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _expired(batch: dict) -> bool:
    value = batch.get("expires_at")
    if not value:
        return True
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) <= _now()


def criteria_ready(config: dict) -> bool:
    return criteria.is_finalized(config.get("autopilot"))


# ------------------------------------------------------------------------ lookups


def open_batch(conn: sqlite3.Connection) -> dict | None:
    rows = db.query("SELECT * FROM autopilot_batches WHERE status IN ('proposed', 'approved') "
                    "ORDER BY id DESC LIMIT 1", conn=conn)
    return rows[0] if rows else None


def get_batch(conn: sqlite3.Connection, batch_id: int | None) -> dict:
    batch = db.get("autopilot_batches", batch_id, conn=conn) if batch_id else open_batch(conn)
    if batch is None:
        raise ValidationError(f"autopilot batch {batch_id} not found" if batch_id else "no open autopilot batch")
    return batch


def batch_items(conn: sqlite3.Connection, batch_id: int) -> list[dict]:
    return db.query(
        "SELECT i.*, j.company, j.title FROM autopilot_items i JOIN jobs j ON j.id = i.job_id "
        "WHERE i.batch_id = ? ORDER BY i.id", (batch_id,), conn=conn)


def summary(conn: sqlite3.Connection, batch: dict) -> dict:
    items = batch_items(conn, batch["id"])
    counts: dict[str, int] = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"batch": db.get("autopilot_batches", batch["id"], conn=conn), "items": items, "counts": counts}


# ----------------------------------------------------------------------- propose


def _latest_assessment(conn: sqlite3.Connection, job_id: int) -> dict | None:
    rows = db.query("SELECT fit_band, scam_risk FROM assessments WHERE job_id = ? ORDER BY id DESC LIMIT 1",
                    (job_id,), conn=conn)
    return rows[0] if rows else None


def _pick_resume(conn: sqlite3.Connection, job_id: int, config: dict) -> dict | None:
    if config.get("resume_mode") == "fixed":
        return db.get("resumes", config.get("fixed_resume_id"), conn=conn) if config.get("fixed_resume_id") else None
    rows = db.query("SELECT * FROM resumes WHERE (kind = 'tailored' AND job_id = ?) OR kind = 'original' "
                    "ORDER BY CASE kind WHEN 'tailored' THEN 0 ELSE 1 END, id DESC LIMIT 1",
                    (job_id,), conn=conn)
    return rows[0] if rows else None


def board_of(host: str) -> str:
    """The daily-cap board for an apply host: linkedin, naukri or ats (company and ATS pages)."""
    for board, suffix in BOARD_SUFFIXES.items():
        if gate.host_matches(host, (suffix,)):
            return board
    return "ats"


def _apply_url_problem(url: str, config: dict) -> str:
    host = gate.host_of(url)
    if not host:
        return "no usable apply URL: pass --apply-url JOB=URL with the company's application page"
    board = board_of(host)
    if board != "ats":
        if board not in ((config.get("autopilot") or {}).get("boards") or []):
            return (f"{board} is not in your Autopilot boards: add it with 'autopilot setup --board {board}' "
                    "after the terms warning, or apply yourself")
        if gate.board_job(url) is None:
            return f"{url} is not one {board} job's page: give the job's own {board} URL"
        return ""
    if gate.is_job_board(host):
        return (f"{host} is a job board Autopilot does not apply on: pass --apply-url with the company's "
                "page, or apply yourself")
    return ""


def _gate_problem(conn: sqlite3.Connection, job: dict, config: dict) -> str:
    excluded = {normalise_company(c) for c in (config.get("autopilot") or {}).get("exclude_companies", [])}
    if job.get("company") and normalise_company(job["company"]) in excluded:
        return "company is on your exclude list"
    if store.active_application(conn, job["id"]):
        return "already in the application tracker"
    assessment = _latest_assessment(conn, job["id"])
    if not assessment or assessment["fit_band"] is None or assessment["scam_risk"] is None:
        return f"not fit-scored and scam-checked yet: run 'job triage' (or 'job assess {job['id']}')"
    threshold = float(config.get("fit_threshold") or 0)
    if assessment["fit_band"] < threshold:
        return f"fit band {assessment['fit_band']:g} is below your threshold {threshold:g}"
    if assessment["scam_risk"] != "low":
        return f"scam risk is {assessment['scam_risk']}: check it with /jobwise:scam-check"
    return ""


def _resume_problem(resume: dict | None) -> str:
    if resume is None:
        return "no resume to upload: import one with /jobwise:import"
    path = Path(resume["path"])
    if path.suffix.lower() not in UPLOADABLE:
        return f"resume {resume['id']} is {path.suffix or 'not a file'}: render a PDF with 'resume render'"
    if not path.is_file():
        return f"resume {resume['id']} file is missing: {path}"
    return ""


def _candidate(conn: sqlite3.Connection, job_id: int, apply_urls: dict[int, str], config: dict) -> dict:
    """{"job_id", "apply_url", "resume_id"} for a job that passes, or {"job_id", "reason"}."""
    job = db.get("jobs", job_id, conn=conn)
    if job is None:
        return {"job_id": job_id, "reason": "job not found"}
    url = (apply_urls.get(job_id) or job.get("url") or "").strip()
    problem = _gate_problem(conn, job, config) or _apply_url_problem(url, config)
    resume = None if problem else _pick_resume(conn, job_id, config)
    problem = problem or _resume_problem(resume)
    if problem:
        return {"job_id": job_id, "company": job.get("company"), "title": job.get("title"), "reason": problem}
    return {"job_id": job_id, "apply_url": url, "resume_id": resume["id"]}


def propose(conn: sqlite3.Connection, job_ids: list[int], apply_urls: dict[int, str], room: dict[str, int],
            size: int) -> dict:
    """Create a proposed batch from the jobs that pass every gate: at most ``size`` items,
    and per board no more than ``room`` (today's cap left)."""
    current = open_batch(conn)
    if current and current["status"] == "approved" and not _expired(current):
        raise ValidationError(f"autopilot batch {current['id']} is still running: finish it or run "
                              "'autopilot end' first")
    config = paths.load_config()
    accepted, excluded = [], []
    for job_id in dict.fromkeys(job_ids):
        found = _candidate(conn, job_id, apply_urls, config)
        if "reason" not in found:
            board = board_of(gate.host_of(found["apply_url"]))
            taken = sum(1 for a in accepted if board_of(gate.host_of(a["apply_url"])) == board)
            if len(accepted) >= size:
                found = {**found, "reason": "over the batch size"}
            elif taken >= room.get(board, 0):
                found = {**found, "reason": f"over today's {board} cap"}
        (excluded if "reason" in found else accepted).append(found)
    if not accepted:
        raise ValidationError("no job passed the Autopilot gates", data={"excluded": excluded})
    if current:
        _close(conn, current, "cancelled", "replaced by a new batch")
    batch_id = db.insert("autopilot_batches", {"status": "proposed", "created_at": db.utc_now()}, conn=conn)
    for item in accepted:
        db.insert("autopilot_items", {**item, "batch_id": batch_id, "apply_host": gate.host_of(item["apply_url"])},
                  conn=conn)
    audit.log("autopilot.batch.propose", f"autopilot_batch:{batch_id}", actor=ACTOR,
              details={"jobs": [i["job_id"] for i in accepted], "excluded": len(excluded)}, conn=conn)
    return {**summary(conn, {"id": batch_id}), "excluded": excluded}


# ----------------------------------------------------------------------- approve


def approve(conn: sqlite3.Connection, batch_id: int, hours: int) -> dict:
    """Approve a proposed batch, only with the user's typed "yes, apply batch N"."""
    if paths.load_config().get("run_mode") != "autopilot":
        raise ValidationError("Autopilot is off (run_mode safe): turn it on with 'autopilot on' first")
    if not 1 <= hours <= MAX_HOURS:
        raise ValidationError(f"--hours must be between 1 and {MAX_HOURS}")
    batch = get_batch(conn, batch_id)
    if batch["status"] != "proposed":
        raise ValidationError(f"autopilot batch {batch['id']} is {batch['status']}, not proposed")
    session.consume_approval(batch["id"])
    expires_at = _iso(_now() + timedelta(hours=hours))
    db.update("autopilot_batches", batch["id"], {"status": "approved", "approved_at": db.utc_now(),
                                                 "expires_at": expires_at}, conn=conn)
    items = batch_items(conn, batch["id"])
    audit.log("autopilot.batch.approve", f"autopilot_batch:{batch['id']}", approval="user",
              details={"jobs": [i["job_id"] for i in items], "expires_at": expires_at, "typed": True}, conn=conn)
    conn.commit()
    batch = db.get("autopilot_batches", batch["id"], conn=conn)
    session.write_session(batch, None)
    session.start_apply_session(batch)
    return summary(conn, batch)


# ------------------------------------------------------------------------- items


def _running_batch(conn: sqlite3.Connection, item: dict) -> dict:
    batch = db.get("autopilot_batches", item["batch_id"], conn=conn)
    if batch["status"] != "approved":
        raise ValidationError(f"autopilot batch {batch['id']} is {batch['status']}, not approved")
    if _expired(batch):
        raise ValidationError(f"autopilot batch {batch['id']} approval has expired: end it and propose a new one")
    return batch


def _allowed_hosts(apply_host: str, portal_url: str | None) -> list[str]:
    """The exact apply host, its company domain (not shared hosting or an ATS), and one ATS
    portal; on LinkedIn or Naukri only the board's main host, and no portal."""
    board = board_of(apply_host)
    if board != "ats":
        if portal_url:
            raise ValidationError(f"--portal-url is for company items: park this {board} item with the "
                                  "company-site URL instead")
        return [gate.BOARD_MAIN_HOSTS[board]]
    hosts = [apply_host]
    own = registrable_domain(apply_host)
    if own and own != apply_host and not gate.host_matches(apply_host, gate.ATS_SUFFIXES) \
            and not gate.host_matches(own, gate.SHARED_HOSTING_SUFFIXES):
        hosts.append(own)
    if portal_url:
        portal = gate.host_of(portal_url)
        if not portal or gate.is_job_board(portal) or not gate.host_matches(portal, gate.ATS_SUFFIXES):
            raise ValidationError("--portal-url must be an applicant-tracking system page "
                                  "(Greenhouse, Lever, Ashby, Workday, ...), not a job board")
        hosts.append(portal)
    return list(dict.fromkeys(hosts))


def _resume_pin(conn: sqlite3.Connection, item: dict) -> tuple[str, str]:
    resume = db.get("resumes", item["resume_id"], conn=conn) if item["resume_id"] else None
    path = Path(resume["path"]).resolve() if resume else None
    if path is None or not path.is_file():
        raise ValidationError(f"the resume for autopilot item {item['id']} is missing: park the item")
    return str(path), session.file_sha256(path)


def start_item(conn: sqlite3.Connection, item_id: int, portal_url: str | None = None) -> dict:
    """Mark an item in progress and point the guard at it (after the commit)."""
    item = db.get("autopilot_items", item_id, conn=conn)
    if item is None:
        raise ValidationError(f"autopilot item {item_id} not found")
    batch = _running_batch(conn, item)
    busy = db.query("SELECT id FROM autopilot_items WHERE batch_id = ? AND status = 'in_progress'",
                    (batch["id"],), conn=conn)
    if busy:
        raise ValidationError(f"autopilot item {busy[0]['id']} is still in progress: finish it with 'autopilot done'")
    if item["status"] != "queued":
        raise ValidationError(f"autopilot item {item_id} is {item['status']}, not queued")
    hosts = _allowed_hosts(item["apply_host"], portal_url)
    resume_path, resume_sha = _resume_pin(conn, item)
    started_at = db.utc_now()
    db.update("autopilot_items", item_id, {"status": "in_progress", "started_at": started_at}, conn=conn)
    audit.log("autopilot.item.start", f"autopilot_item:{item_id}", actor=ACTOR,
              details={"batch_id": batch["id"], "job_id": item["job_id"], "hosts": hosts}, conn=conn)
    conn.commit()
    current = {"item_id": item_id, "job_id": item["job_id"], "started_at": started_at, "allowed_hosts": hosts,
               "resume_path": resume_path, "resume_sha256": resume_sha}
    found = gate.board_job(item["apply_url"]) if board_of(item["apply_host"]) != "ats" else None
    if found:
        current["board_job"] = {"board": found[0], "id": found[1]}
    session.write_session(batch, current)
    return {**db.get("autopilot_items", item_id, conn=conn), "allowed_hosts": hosts, "resume_path": resume_path}


def _channel(item: dict) -> str:
    board = board_of(item["apply_host"])
    if board != "ats":
        return board
    return "ats" if gate.host_matches(item["apply_host"], gate.ATS_SUFFIXES) else "company_site"


def _record_submitted(conn: sqlite3.Connection, item: dict) -> int:
    """Log the submission; an existing tracker row is reused, and a fit threshold raised
    since the batch was proposed does not block recording what was already sent."""
    note = f"Autopilot batch {item['batch_id']}"
    existing = store.active_application(conn, item["job_id"])
    if existing and existing["status"] != "to_apply":
        return existing["id"]
    for reason in (None, f"{note}: fit checked when the batch was proposed"):
        try:
            if existing:
                return store.update_application(conn, existing["id"], {"status": "applied",
                                                                       "override_reason": reason})["application"]["id"]
            return store.add_application(conn, {"job_id": item["job_id"], "channel": _channel(item),
                                                "status": "applied", "date_applied": None, "notes": note,
                                                "resume_id": item["resume_id"], "follow_up_date": None,
                                                "override_reason": reason})["application"]["id"]
        except ValidationError:
            if reason:
                raise
    raise AssertionError("unreachable")


def _tracker_row(conn: sqlite3.Connection, item: dict, result: str, reason: str | None) -> int | None:
    if result == "submitted":
        return _record_submitted(conn, item)
    if result not in NEEDS_USER or store.active_application(conn, item["job_id"]):
        return None
    added = store.add_application(conn, {"job_id": item["job_id"], "channel": _channel(item), "status": "to_apply",
                                         "date_applied": None, "resume_id": item["resume_id"],
                                         "follow_up_date": None, "override_reason": None,
                                         "notes": f"Autopilot {result} (batch {item['batch_id']}): {reason}"})
    return added["application"]["id"]


def _finish_checks(item: dict | None, item_id: int, result: str, reason: str | None) -> None:
    if item is None:
        raise ValidationError(f"autopilot item {item_id} not found")
    if item["status"] != "in_progress":
        raise ValidationError(f"autopilot item {item_id} is {item['status']}, not in progress")
    if result not in FINISH_RESULTS:
        raise ValidationError(f"result must be one of {', '.join(FINISH_RESULTS)}")
    if result != "submitted" and not reason:
        raise ValidationError(f"--reason is required for {result}")


def finish_item(conn: sqlite3.Connection, item_id: int, result: str, reason: str | None) -> dict:
    """Record how an item ended, add it to the tracker, and release the guard."""
    item = db.get("autopilot_items", item_id, conn=conn)
    reason = (reason or "").strip() or None
    _finish_checks(item, item_id, result, reason)
    batch = db.get("autopilot_batches", item["batch_id"], conn=conn)
    warning = None
    try:
        app_id = _tracker_row(conn, item, result, reason)
    except ValidationError as exc:
        app_id, warning = None, f"not added to the tracker: {exc}. Add it with /jobwise:track."
    db.update("autopilot_items", item_id, {"status": result, "reason": reason, "application_id": app_id,
                                           "finished_at": db.utc_now()}, conn=conn)
    audit.log("autopilot.item.done", f"autopilot_item:{item_id}", actor=ACTOR,
              details={"batch_id": batch["id"], "job_id": item["job_id"], "result": result,
                       "application_id": app_id}, conn=conn)
    left = db.query("SELECT COUNT(*) AS n FROM autopilot_items WHERE batch_id = ? AND status = 'queued'",
                    (batch["id"],), conn=conn)[0]["n"]
    if left == 0:
        _close(conn, batch, "done", None)
    else:
        conn.commit()
        if session.session_batch() == batch["id"]:
            session.write_session(batch, None)
    return {"item": db.get("autopilot_items", item_id, conn=conn), "application_id": app_id,
            "queued_left": left, "warning": warning,
            "count_cap": board_of(item["apply_host"]) if result == "submitted" else None}


# ------------------------------------------------------------------------- close


def _close(conn: sqlite3.Connection, batch: dict, status: str, reason: str | None) -> None:
    for item in batch_items(conn, batch["id"]):
        if item["status"] in ("queued", "in_progress"):
            db.update("autopilot_items", item["id"], {"status": "skipped", "reason": reason or "batch ended",
                                                      "finished_at": db.utc_now()}, conn=conn)
    db.update("autopilot_batches", batch["id"], {"status": status, "finished_at": db.utc_now()}, conn=conn)
    audit.log(f"autopilot.batch.{'end' if status == 'done' else 'cancel'}", f"autopilot_batch:{batch['id']}",
              actor=ACTOR, details={"status": status}, conn=conn)
    conn.commit()
    session.clear(batch["id"])


def end(conn: sqlite3.Connection, batch_id: int | None) -> dict:
    """Close the open batch (or ``batch_id``): queued items are skipped, the guard asks again."""
    batch = get_batch(conn, batch_id)
    if batch["status"] in OPEN_STATUSES:
        _close(conn, batch, "done" if batch["status"] == "approved" else "cancelled", None)
    else:
        session.clear(batch["id"])
    return summary(conn, batch)
