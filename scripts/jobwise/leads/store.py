"""Import runs, cross-run de-duplication and queries for company hiring contacts.

Every `leads add` is one row in ``lead_runs``. A record is:

* **added** - a new role address (its company is created, or its blank details filled);
* **duplicate** - the address (lower-case) is already saved, from an earlier run or
  earlier in the same file; the result names the run and date that first saved it;
* **rejected** - it breaks a rule in `validate` (the reason is returned).

Re-running the same input therefore adds nothing.
"""

from __future__ import annotations

import sqlite3

from .. import audit, db
from ..output import ValidationError
from ..tracker import dates
from . import validate

COMPANY_DETAILS = ("website", "careers_url", "industry", "size", "headquarters", "hiring_roles", "notes")
CONTACT_SELECT = (
    "SELECT c.id, c.email, c.status, c.status_at, c.source_url, c.run_id, c.created_at,"
    " co.id AS company_id, co.name AS company, co.domain, co.website, co.careers_url, co.industry,"
    " co.size, co.headquarters, co.hiring_roles, co.notes"
    " FROM lead_contacts c JOIN lead_companies co ON co.id = c.company_id"
)


def _existing(conn: sqlite3.Connection, email: str) -> dict | None:
    rows = db.query(
        "SELECT c.id, c.run_id, r.started_at FROM lead_contacts c JOIN lead_runs r ON r.id = c.run_id"
        " WHERE c.email = ?", (email,), conn=conn)
    return rows[0] if rows else None


def _company_id(conn: sqlite3.Connection, company: dict, run_id: int) -> int:
    """The company row for this domain: created, or its blank details filled (never overwritten)."""
    rows = db.query("SELECT * FROM lead_companies WHERE domain = ?", (company["domain"],), conn=conn)
    if not rows:
        return db.insert("lead_companies", {**company, "run_id": run_id}, conn=conn)
    row = rows[0]
    fill = {key: company[key] for key in COMPANY_DETAILS if company.get(key) and not row.get(key)}
    if fill:
        db.update("lead_companies", row["id"], fill, conn=conn)
    return row["id"]


def _outcome(index: int, raw, **extra) -> dict:
    return {"index": index, "company": validate.peek(raw, "name"), "email": validate.peek(raw, "email"), **extra}


def _import_one(conn: sqlite3.Connection, index: int, raw, run: dict) -> dict:
    try:
        lead = validate.check_record(raw)
    except validate.Rejected as exc:
        return _outcome(index, raw, outcome="rejected", reason=str(exc))
    earlier = _existing(conn, lead["email"])
    if earlier:
        same = earlier["run_id"] == run["id"]
        return _outcome(index, raw, email=lead["email"], outcome="duplicate", contact_id=earlier["id"],
                        run_id=earlier["run_id"], run_date=dates.local_date(earlier["started_at"]),
                        reason="repeated in this file" if same else "saved by an earlier run")
    company_id = _company_id(conn, lead["company"], run["id"])
    contact_id = db.insert("lead_contacts", {
        "company_id": company_id, "email": lead["email"], "source_url": lead["source_url"],
        "run_id": run["id"], "status": "active"}, conn=conn)
    return _outcome(index, raw, company=lead["company"]["name"], email=lead["email"], outcome="added",
                    contact_id=contact_id, company_id=company_id)


def import_records(conn: sqlite3.Connection, records: list, *, source: str | None,
                   input_file: str | None) -> dict:
    """Record one run and import every record; return the run and per-record outcomes."""
    started = db.utc_now()
    run_id = db.insert("lead_runs", {"started_at": started, "source": source, "input_file": input_file,
                                     "received": len(records)}, conn=conn)
    run = {"id": run_id, "started_at": started}
    outcomes = [_import_one(conn, index, raw, run) for index, raw in enumerate(records, 1)]
    counts = {key: sum(1 for item in outcomes if item["outcome"] == value)
              for key, value in (("added", "added"), ("duplicates", "duplicate"), ("rejected", "rejected"))}
    db.update("lead_runs", run_id, {**counts, "finished_at": db.utc_now()}, conn=conn)
    audit.log("leads.add", f"lead_run/{run_id}", details={"received": len(records), **counts,
                                                         "source": source}, conn=conn)
    return {"run": get_run(conn, run_id), "records": outcomes}


# ------------------------------------------------------------------- queries


def get_run(conn: sqlite3.Connection, run_id: int | None = None) -> dict:
    """A run by id, or the latest run."""
    if run_id is None:
        rows = db.query("SELECT * FROM lead_runs ORDER BY id DESC LIMIT 1", conn=conn)
        if not rows:
            raise ValidationError("no leads runs yet: run 'leads add --file <records.json>' first")
        return rows[0]
    row = db.get("lead_runs", run_id, conn=conn)
    if row is None:
        raise ValidationError(f"leads run {run_id} not found")
    return row


def runs(conn: sqlite3.Connection, limit: int) -> list[dict]:
    return db.query("SELECT * FROM lead_runs ORDER BY id DESC LIMIT ?", (limit,), conn=conn)


def contacts(conn: sqlite3.Connection, *, run_id: int | None = None, since: str | None = None,
             status: str | None = None) -> list[dict]:
    """Contacts with their company details, oldest first, optionally filtered."""
    clauses, params = [], []
    if run_id is not None:
        clauses.append("c.run_id = ?")
        params.append(run_id)
    if status:
        clauses.append("c.status = ?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.query(f"{CONTACT_SELECT}{where} ORDER BY c.id", params, conn=conn)
    if since:
        rows = [row for row in rows if (dates.local_date(row["created_at"]) or "") >= since]
    return rows


def find_contact(conn: sqlite3.Connection, ref: str) -> dict:
    """A contact by id or by email address."""
    text = ref.strip().lower()
    if text.isdigit():
        rows = db.query(f"{CONTACT_SELECT} WHERE c.id = ?", (int(text),), conn=conn)
    else:
        rows = db.query(f"{CONTACT_SELECT} WHERE c.email = ?", (text,), conn=conn)
    if not rows:
        raise ValidationError(f"no saved lead contact {ref!r}")
    return rows[0]
