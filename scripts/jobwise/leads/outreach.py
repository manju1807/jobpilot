"""Templated cold outreach to saved company hiring contacts, with safeguards.

* A template is text with ``{placeholder}`` names from `PLACEHOLDERS`. Its body must use
  ``{company}``, so no two companies get the same message; unknown names are refused.
  An optional first line ``Subject: ...`` sets the subject.
* Every message gets `OPT_OUT_LINE` appended.
* Contacts are picked only when active (not opted out or bounced), never drafted for or
  emailed before, at a company that has not opted out, has no pending draft and was not
  emailed in the last `COOLDOWN_DAYS` days; one address per company per batch.
* At most `MAX_PER_DAY` messages are drafted per local day (skipped ones do not count).

Jobwise never sends. The user sends each message; `mark_sent` records it.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone

from .. import audit, db
from ..output import ValidationError
from ..profile.keys import NAME, TRUSTED
from ..tracker import dates

PLACEHOLDERS = ("company", "role", "candidate_name", "sender_line", "careers_url", "industry",
                "headquarters", "hiring_roles", "domain")
REQUIRED_PLACEHOLDER = "company"
OPT_OUT_LINE = "If you'd rather not hear from me, reply 'unsubscribe' and I won't write again."
DEFAULT_SUBJECT = "Interest in {role} roles at {company}"
DEFAULT_ROLE = "open roles"
DEFAULT_LIMIT = 20
MAX_PER_DAY = 50
COOLDOWN_DAYS = 90
MAX_TEMPLATE_CHARS = 5000
MAX_SUBJECT_CHARS = 150
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_BRACES_RE = re.compile(r"\{[^{}]*\}|[{}]")
_SUBJECT_RE = re.compile(r"^\s*subject\s*:\s*(.+)$", re.IGNORECASE)


# ------------------------------------------------------------------ template


def parse_template(text: str, subject: str | None = None) -> dict:
    """Split ``Subject:`` from the body and check every placeholder."""
    lines = text.strip().splitlines()
    if lines and _SUBJECT_RE.match(lines[0]):
        subject = subject or _SUBJECT_RE.match(lines[0]).group(1).strip()
        lines = lines[1:]
    body = "\n".join(lines).strip()
    subject = (subject or DEFAULT_SUBJECT).strip()
    if not body:
        raise ValidationError("the template has no body")
    if len(body) > MAX_TEMPLATE_CHARS or len(subject) > MAX_SUBJECT_CHARS:
        raise ValidationError(f"keep the body under {MAX_TEMPLATE_CHARS} and the subject under "
                              f"{MAX_SUBJECT_CHARS} characters")
    used = set(_PLACEHOLDER_RE.findall(body)) | set(_PLACEHOLDER_RE.findall(subject))
    braces = {m.strip("{}") for m in _BRACES_RE.findall(body + "\n" + subject)}
    unknown = sorted((used | braces) - set(PLACEHOLDERS))
    if unknown:
        raise ValidationError(f"unknown placeholder(s) {', '.join('{' + n + '}' for n in unknown)}; "
                              f"use {', '.join('{' + n + '}' for n in PLACEHOLDERS)}")
    if REQUIRED_PLACEHOLDER not in _PLACEHOLDER_RE.findall(body):
        raise ValidationError("the template body must use {company}: every message is personalised "
                              "per company (no mass mailing)")
    return {"subject": subject, "body": body, "uses": sorted(used)}


def render(text: str, values: dict) -> str:
    return _PLACEHOLDER_RE.sub(lambda match: values.get(match.group(1)) or "", text)


def with_opt_out(body: str) -> str:
    body = body.rstrip()
    return body if body.endswith(OPT_OUT_LINE) else f"{body}\n\n{OPT_OUT_LINE}"


def candidate_name(conn: sqlite3.Connection) -> str | None:
    """The user's name from a trusted profile fact, if any."""
    rows = db.query("SELECT value_json, provenance FROM candidate_facts WHERE key = ?", (NAME,), conn=conn)
    if not rows or rows[0]["provenance"] not in TRUSTED:
        return None
    value = db.loads(rows[0]["value_json"])
    if not isinstance(value, str):
        return None
    return value.strip() or None


def sender_values(conn: sqlite3.Connection, template: dict, name: str | None, sender: str | None) -> dict:
    name = (name or "").strip() or candidate_name(conn)
    sender = (sender or "").strip() or name
    if "candidate_name" in template["uses"] and not name:
        raise ValidationError("the template uses {candidate_name}: pass --candidate-name or confirm "
                              "identity.name with /jobwise:profile")
    if "sender_line" in template["uses"] and not sender:
        raise ValidationError("the template uses {sender_line}: pass --sender-line")
    return {"candidate_name": name or "", "sender_line": sender or ""}


# ----------------------------------------------------------------- selection


def used_today(conn: sqlite3.Connection, day: str) -> int:
    rows = db.query("SELECT COUNT(*) AS n FROM lead_messages m JOIN lead_batches b ON b.id = m.batch_id"
                    " WHERE b.local_date = ? AND m.status <> 'skipped'", (day,), conn=conn)
    return int(rows[0]["n"])


def eligible(conn: sqlite3.Connection) -> list[dict]:
    """Active contacts that may be written to now, one per company, oldest first."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=COOLDOWN_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = db.query(
        "SELECT c.id, c.email, co.id AS company_id, co.name AS company, co.domain, co.careers_url,"
        " co.industry, co.headquarters, co.hiring_roles"
        " FROM lead_contacts c JOIN lead_companies co ON co.id = c.company_id"
        " WHERE c.status = 'active'"
        " AND NOT EXISTS (SELECT 1 FROM lead_messages m WHERE m.contact_id = c.id"
        "   AND m.status IN ('drafted', 'sent'))"
        " AND NOT EXISTS (SELECT 1 FROM lead_contacts o WHERE o.company_id = c.company_id"
        "   AND o.status = 'opted_out')"
        " AND NOT EXISTS (SELECT 1 FROM lead_messages m JOIN lead_contacts o ON o.id = m.contact_id"
        "   WHERE o.company_id = c.company_id AND (m.status = 'drafted'"
        "   OR (m.status = 'sent' AND m.sent_at >= ?)))"
        " ORDER BY c.id", (cutoff,), conn=conn)
    seen: set[int] = set()
    picked = []
    for row in rows:
        if row["company_id"] not in seen:
            seen.add(row["company_id"])
            picked.append(row)
    return picked


def _values(contact: dict, role: str | None, sender: dict) -> dict:
    return {**sender, "company": contact["company"], "domain": contact["domain"],
            "role": role or contact.get("hiring_roles") or DEFAULT_ROLE,
            "careers_url": contact.get("careers_url") or "", "industry": contact.get("industry") or "",
            "headquarters": contact.get("headquarters") or "",
            "hiring_roles": contact.get("hiring_roles") or ""}


# --------------------------------------------------------------------- draft


def draft(conn: sqlite3.Connection, template: dict, *, limit: int, role: str | None, sender: dict,
          template_name: str) -> dict:
    """Render one message per eligible contact, within today's cap; return the batch."""
    day = dates.today().isoformat()
    used = used_today(conn, day)
    room = MAX_PER_DAY - used
    if room < 1:
        raise ValidationError(f"today's outreach cap is used up ({used}/{MAX_PER_DAY}); try again tomorrow")
    picked = eligible(conn)[: min(limit, room)]
    cap = {"date": day, "used": used, "cap": MAX_PER_DAY}
    if not picked:
        return {"batch": None, "messages": [], "skipped": [], "cap": cap}
    seen_bodies = {row["body"]: row["company_id"] for row in db.query(
        "SELECT m.body, c.company_id FROM lead_messages m JOIN lead_contacts c ON c.id = m.contact_id",
        conn=conn)}
    batch_id = db.insert("lead_batches", {"created_at": db.utc_now(), "local_date": day, "status": "drafted",
                                          "template": template_name, "role": role}, conn=conn)
    messages, skipped = [], []
    for contact in picked:
        values = _values(contact, role, sender)
        body = with_opt_out(render(template["body"], values))
        if seen_bodies.get(body, contact["company_id"]) != contact["company_id"]:
            skipped.append({"contact_id": contact["id"], "email": contact["email"],
                            "reason": "renders the same text as a message to another company"})
            continue
        seen_bodies[body] = contact["company_id"]
        subject = " ".join(render(template["subject"], values).split())
        message_id = db.insert("lead_messages", {"batch_id": batch_id, "contact_id": contact["id"],
                                                 "to_email": contact["email"], "subject": subject,
                                                 "body": body, "status": "drafted"}, conn=conn)
        messages.append({"id": message_id, "contact_id": contact["id"], "company": contact["company"],
                         "to": contact["email"], "subject": subject, "body": body, "status": "drafted"})
    audit.log("leads.draft", f"lead_batch/{batch_id}", details={"messages": len(messages),
              "skipped": len(skipped), "template": template_name}, conn=conn)
    cap["used"] = used + len(messages)
    return {"batch": db.get("lead_batches", batch_id, conn=conn), "messages": messages,
            "skipped": skipped, "cap": cap}


# ------------------------------------------------------------- status changes


def batch_messages(conn: sqlite3.Connection, batch_id: int | None) -> dict:
    if batch_id is None:
        rows = db.query("SELECT * FROM lead_batches ORDER BY id DESC LIMIT 1", conn=conn)
    else:
        rows = db.query("SELECT * FROM lead_batches WHERE id = ?", (batch_id,), conn=conn)
    if not rows:
        raise ValidationError("no outreach batch found: run 'leads draft --template <file>' first")
    messages = db.query(
        "SELECT m.id, m.contact_id, co.name AS company, m.to_email AS 'to', m.subject, m.body, m.status,"
        " m.reason, m.sent_at FROM lead_messages m JOIN lead_contacts c ON c.id = m.contact_id"
        " JOIN lead_companies co ON co.id = c.company_id WHERE m.batch_id = ? ORDER BY m.id",
        (rows[0]["id"],), conn=conn)
    return {"batch": rows[0], "messages": messages}


def _close_finished_batches(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE lead_batches SET status = 'done' WHERE status = 'drafted' AND NOT EXISTS"
                 " (SELECT 1 FROM lead_messages m WHERE m.batch_id = lead_batches.id AND m.status = 'drafted')")


def set_messages(conn: sqlite3.Connection, ids: list[int], status: str, reason: str | None = None) -> list[dict]:
    """Move drafted messages to sent or skipped; all ids are checked before any write."""
    rows = {row["id"]: row for row in db.query(
        f"SELECT id, status FROM lead_messages WHERE id IN ({', '.join('?' for _ in ids)})", ids, conn=conn)}
    missing = [i for i in ids if i not in rows]
    if missing:
        raise ValidationError(f"no outreach message {', '.join(map(str, missing))}")
    wrong = [i for i in ids if rows[i]["status"] not in ("drafted", status)]
    if wrong:
        raise ValidationError(f"message(s) {', '.join(map(str, wrong))} are not drafted "
                              f"({', '.join(rows[i]['status'] for i in wrong)})")
    results = []
    for message_id in dict.fromkeys(ids):
        if rows[message_id]["status"] == status:
            results.append({"id": message_id, "status": status, "changed": False})
            continue
        values = {"status": status, "reason": reason}
        if status == "sent":
            values["sent_at"] = db.utc_now()
        db.update("lead_messages", message_id, values, conn=conn)
        results.append({"id": message_id, "status": status, "changed": True})
    _close_finished_batches(conn)
    audit.log(f"leads.{status}", "lead_messages", details={"ids": list(dict.fromkeys(ids))}, conn=conn)
    return results


def suppress(conn: sqlite3.Connection, contact: dict, status: str) -> dict:
    """Mark a contact opted_out or bounced and skip its pending drafts.

    Opting out suppresses the whole company (every address, every pending draft); a bounce
    only that address. An opted-out contact is never turned back into bounced.
    """
    new_status = "opted_out" if contact["status"] == "opted_out" else status
    db.update("lead_contacts", contact["id"], {"status": new_status, "status_at": db.utc_now()}, conn=conn)
    scope = ("SELECT id FROM lead_contacts WHERE company_id = ?", contact["company_id"]) \
        if status == "opted_out" else ("SELECT ?", contact["id"])
    cursor = conn.execute(
        f"UPDATE lead_messages SET status = 'skipped', reason = ?, updated_at = ?"
        f" WHERE status = 'drafted' AND contact_id IN ({scope[0]})",
        (status.replace("_", " "), db.utc_now(), scope[1]))
    _close_finished_batches(conn)
    audit.log(f"leads.{status}", f"lead_contact/{contact['id']}",
              details={"email": contact["email"], "skipped_drafts": cursor.rowcount}, conn=conn)
    return {"contact_id": contact["id"], "email": contact["email"], "status": new_status,
            "skipped_drafts": cursor.rowcount}
