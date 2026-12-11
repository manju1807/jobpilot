"""`contact` group: professional contacts and outreach drafts (architecture.md sections 8, 11).

Verbs:
* `contact add --name N [--company] [--role] [--channel] [--profile-url] [--notes]`
* `contact list [--company C] [--job ID]`
* `contact log-outreach --contact ID [--job ID] --kind K --channel C --message-file PATH|- [--status draft|sent]`
* `contact update-outreach <id> [--status sent|replied|no_reply] [--response TEXT | --response-file PATH|-]`

Only public, professional context is stored (references/safety.md, rule 4): personal
phone numbers and personal email addresses are rejected. Messages are drafts until the
user says they sent them. Every write is audited.
"""

from __future__ import annotations

import re
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .. import audit, db
from ..cli import group_parser
from ..output import Result, UsageError, ValidationError

CONTACT_CHANNELS = ("linkedin", "email", "referral_portal", "event", "other")
OUTREACH_CHANNELS = ("linkedin_note", "linkedin_message", "email", "referral_portal", "other")
KINDS = ("referral", "recruiter", "followup", "thanks")
LOG_STATUSES = ("draft", "sent")
UPDATE_STATUSES = ("sent", "replied", "no_reply")
# Allowed status changes for update-outreach. A message must be marked sent before a
# reply (or the lack of one) can be recorded.
TRANSITIONS = {
    "draft": ("sent",),
    "sent": ("replied", "no_reply"),
    "no_reply": ("replied",),
    "replied": ("replied",),
}
# LinkedIn connection-request notes are limited to 300 characters.
CHANNEL_LIMITS = {"linkedin_note": 300}
MAX_MESSAGE_CHARS = 8000
MIN_PHONE_DIGITS = 10
PERSONAL_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "hotmail.com", "outlook.com", "live.com", "msn.com",
    "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com",
    "rediffmail.com", "mail.com", "yandex.com", "yandex.ru", "gmx.com", "gmx.net",
    "qq.com", "163.com", "126.com",
})
PERSONAL_EMAIL_PREFIXES = ("yahoo.", "ymail.", "gmx.", "yandex.")
_EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_PHONE_RE = re.compile(r"\+?\(?\d[\d\s().-]{8,}\d")
_URL_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "contact", "professional contacts and outreach drafts")
    _register_add(verbs)
    _register_list(verbs)
    _register_log(verbs)
    _register_update(verbs)


def _register_add(verbs) -> None:
    add = verbs.add_parser("add", help="add a contact (public, professional details only)")
    add.add_argument("--name", required=True)
    add.add_argument("--company")
    add.add_argument("--role")
    add.add_argument("--channel", choices=CONTACT_CHANNELS, help="preferred channel")
    add.add_argument("--profile-url", help="public professional profile, http(s) only")
    add.add_argument("--notes", help="public professional context, e.g. how you know them")
    add.set_defaults(func=cmd_add)


def _register_list(verbs) -> None:
    list_ = verbs.add_parser("list", help="list contacts with their outreach history")
    list_.add_argument("--company", help="company name contains this text (case-insensitive)")
    list_.add_argument("--job", type=int, help="contacts linked to this job or at its company")
    list_.set_defaults(func=cmd_list)


def _register_log(verbs) -> None:
    log = verbs.add_parser("log-outreach", help="record an outreach message (draft by default)")
    log.add_argument("--contact", type=int, required=True, help="contact id")
    log.add_argument("--job", type=int, help="job id the message is about")
    log.add_argument("--kind", choices=KINDS, required=True)
    log.add_argument("--channel", choices=OUTREACH_CHANNELS, required=True)
    log.add_argument("--message-file", required=True, help="UTF-8 text file, or - for stdin")
    log.add_argument("--status", choices=LOG_STATUSES, default="draft")
    log.set_defaults(func=cmd_log_outreach)


def _register_update(verbs) -> None:
    update = verbs.add_parser("update-outreach", help="mark outreach sent, replied or no_reply")
    update.add_argument("outreach_id", type=int)
    update.add_argument("--status", choices=UPDATE_STATUSES)
    response = update.add_mutually_exclusive_group()
    response.add_argument("--response", help="the reply text or a short summary of it")
    response.add_argument("--response-file", help="UTF-8 text file with the reply, or - for stdin")
    update.set_defaults(func=cmd_update_outreach)


# ----------------------------------------------------------------------------- helpers


@contextmanager
def _transaction() -> Iterator[sqlite3.Connection]:
    """Open the workspace DB; commit on success, roll back on error."""
    conn = db.connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def read_text(source: str, label: str) -> str:
    """Read a message from a file path, or from stdin when source is '-'."""
    if source == "-":
        text = sys.stdin.read()
    else:
        path = Path(source)
        if not path.is_file():
            raise UsageError(f"{label} file not found: {source}")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(f"{label} file is not UTF-8 text: {source}") from exc
    text = text.strip()
    if not text:
        raise ValidationError(f"{label} is empty")
    return text


def private_data_problems(fields: dict[str, str | None]) -> list[str]:
    """List personal phone numbers or personal email addresses found in contact fields."""
    problems = []
    for name, value in fields.items():
        if not value or name == "profile_url":
            continue
        for match in _EMAIL_RE.finditer(value):
            domain = match.group(1).lower()
            if domain in PERSONAL_EMAIL_DOMAINS or domain.startswith(PERSONAL_EMAIL_PREFIXES):
                problems.append(f"{name} contains a personal email address")
        for match in _PHONE_RE.finditer(value):
            if sum(char.isdigit() for char in match.group(0)) >= MIN_PHONE_DIGITS:
                problems.append(f"{name} contains a phone number")
    return problems


def _check_contact_fields(fields: dict[str, str | None]) -> None:
    if not fields["name"]:
        raise ValidationError("--name must not be empty")
    url = fields.get("profile_url")
    if url and not _URL_RE.match(url):
        raise ValidationError("--profile-url must be an http(s) URL")
    problems = private_data_problems(fields)
    if problems:
        raise ValidationError(
            "store public, professional context only (references/safety.md rule 4): "
            + "; ".join(sorted(set(problems))),
            data={"errors": sorted(set(problems))},
        )


def _require_row(conn: sqlite3.Connection, table: str, row_id: int, label: str) -> dict:
    row = db.get(table, row_id, conn=conn)
    if row is None:
        raise ValidationError(f"{label} {row_id} not found")
    return row


# ----------------------------------------------------------------------------- add


def _find_duplicate(conn: sqlite3.Connection, name: str, company: str | None) -> dict | None:
    rows = db.query(
        "SELECT * FROM contacts WHERE lower(name) = lower(?) AND lower(coalesce(company, '')) = lower(?)"
        " ORDER BY id LIMIT 1",
        (name, company or ""),
        conn=conn,
    )
    return rows[0] if rows else None


def cmd_add(args) -> Result:
    fields = {
        "name": _clean(args.name),
        "company": _clean(args.company),
        "role": _clean(args.role),
        "channel": args.channel,
        "profile_url": _clean(args.profile_url),
        "notes": _clean(args.notes),
    }
    _check_contact_fields(fields)
    with _transaction() as conn:
        existing = _find_duplicate(conn, fields["name"], fields["company"])
        if existing:
            text = f"Contact {existing['id']} already exists ({existing['name']}); nothing added."
            return Result(data={"id": existing["id"], "created": False}, text=text)
        contact_id = db.insert("contacts", fields, conn=conn)
        details = {key: fields[key] for key in ("name", "company", "role", "channel")}
        audit.log("contact.add", f"contact/{contact_id}", details=details, conn=conn)
    return Result(data={"id": contact_id, "created": True}, text=f"Added contact {contact_id}.")


# ----------------------------------------------------------------------------- list


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _list_filters(conn: sqlite3.Connection, args) -> tuple[list[str], list]:
    clauses, params = [], []
    if args.company:
        clauses.append("lower(coalesce(c.company, '')) LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(args.company.strip().lower())}%")
    if args.job is not None:
        job = _require_row(conn, "jobs", args.job, "job")
        clauses.append(
            "(c.id IN (SELECT contact_id FROM outreach WHERE job_id = ?)"
            " OR (? <> '' AND lower(coalesce(c.company, '')) = lower(?)))"
        )
        company = (job.get("company") or "").strip()
        params.extend([args.job, company, company])
    return clauses, params


def _attach_outreach(conn: sqlite3.Connection, contacts: list[dict]) -> list[dict]:
    if not contacts:
        return []
    ids = [contact["id"] for contact in contacts]
    marks = ", ".join("?" for _ in ids)
    rows = db.query(
        f"SELECT * FROM outreach WHERE contact_id IN ({marks}) ORDER BY id", ids, conn=conn
    )
    history: dict[int, list[dict]] = {contact_id: [] for contact_id in ids}
    for row in rows:
        history[row["contact_id"]].append(row)
    return [{**contact, "outreach": history[contact["id"]]} for contact in contacts]


def _contact_line(contact: dict) -> str:
    where = " @ ".join(part for part in (contact.get("role"), contact.get("company")) if part)
    history = contact["outreach"]
    last = f"last: {history[-1]['kind']} {history[-1]['status']}" if history else "no outreach"
    return f"{contact['id']:>4}  {contact['name']}  {where or '-'}  [{contact.get('channel') or '-'}]  {last}"


def cmd_list(args) -> Result:
    with _transaction() as conn:
        clauses, params = _list_filters(conn, args)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        contacts = db.query(f"SELECT c.* FROM contacts c{where} ORDER BY c.id", params, conn=conn)
        contacts = _attach_outreach(conn, contacts)
    lines = [_contact_line(contact) for contact in contacts]
    return Result(data=contacts, text="\n".join(lines) if lines else "No contacts found.")


# ----------------------------------------------------------------------------- log-outreach


def check_message(message: str, channel: str) -> None:
    limit = CHANNEL_LIMITS.get(channel, MAX_MESSAGE_CHARS)
    if len(message) > limit:
        raise ValidationError(
            f"message is {len(message)} characters; {channel} allows at most {limit}"
        )


def _check_not_mass_message(conn: sqlite3.Connection, message: str, contact_id: int) -> None:
    rows = db.query(
        "SELECT contact_id FROM outreach WHERE message = ? AND contact_id <> ? LIMIT 1",
        (message, contact_id),
        conn=conn,
    )
    if rows:
        raise ValidationError(
            f"the same message is already logged for contact {rows[0]['contact_id']};"
            " personalise each message (no mass messaging)"
        )


def cmd_log_outreach(args) -> Result:
    message = read_text(args.message_file, "message")
    check_message(message, args.channel)
    with _transaction() as conn:
        _require_row(conn, "contacts", args.contact, "contact")
        if args.job is not None:
            _require_row(conn, "jobs", args.job, "job")
        _check_not_mass_message(conn, message, args.contact)
        values = {
            "contact_id": args.contact, "job_id": args.job, "kind": args.kind,
            "message": message, "channel": args.channel, "status": args.status,
            "sent_at": db.utc_now() if args.status == "sent" else None,
        }
        outreach_id = db.insert("outreach", values, conn=conn)
        details = {key: values[key] for key in ("contact_id", "job_id", "kind", "channel", "status")}
        audit.log("outreach.log", f"outreach/{outreach_id}", details={**details, "chars": len(message)}, conn=conn)
    data = {"id": outreach_id, "status": args.status, "chars": len(message)}
    return Result(data=data, text=f"Logged outreach {outreach_id} as {args.status} ({len(message)} chars).")


# ----------------------------------------------------------------------------- update-outreach


def _new_values(row: dict, status: str | None, response: str | None) -> dict:
    current = row["status"]
    target = status or current
    if status and status not in TRANSITIONS.get(current, ()):
        allowed = ", ".join(TRANSITIONS.get(current, ())) or "none"
        raise ValidationError(f"outreach {row['id']} is {current}; it can move to: {allowed}")
    if response and target != "replied":
        raise ValidationError("a response can only be stored with --status replied")
    values: dict = {"status": target}
    if target == "sent" and not row.get("sent_at"):
        values["sent_at"] = db.utc_now()
    if response:
        values["response"] = response
    return values


def cmd_update_outreach(args) -> Result:
    response = _clean(args.response)
    if args.response_file:
        response = read_text(args.response_file, "response")
    if args.status is None and response is None:
        raise UsageError("give --status and/or --response")
    with _transaction() as conn:
        row = _require_row(conn, "outreach", args.outreach_id, "outreach")
        values = _new_values(row, args.status, response)
        db.update("outreach", args.outreach_id, values, conn=conn)
        details = {"from": row["status"], "to": values["status"], "response": bool(response)}
        audit.log("outreach.update", f"outreach/{args.outreach_id}", details=details, conn=conn)
    data = {"id": args.outreach_id, "status": values["status"]}
    return Result(data=data, text=f"Outreach {args.outreach_id} is now {values['status']}.")
