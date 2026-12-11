"""`interview add`, `interview list [--upcoming]` and `interview note` (package F2).

Timestamps are stored as ISO-8601 UTC text (architecture.md section 8). A time given
without an offset is read as the user's local time and converted to UTC.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .. import audit, db
from ..cli import group_parser
from ..io_utils import STDIN_MARK, read_text_arg
from ..output import Result, ValidationError

OUTCOMES = ("pending", "passed", "rejected", "cancelled", "withdrawn")
LIST_SQL = """
SELECT i.*, j.company AS company, j.title AS title
FROM interviews i
LEFT JOIN applications a ON a.id = i.application_id
LEFT JOIN jobs j ON j.id = a.job_id
"""


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "interview", "schedule interviews and record debriefs")
    add = verbs.add_parser("add", help="add an interview round to an application")
    add.add_argument("--application", type=int, required=True, help="application id")
    add.add_argument("--stage", required=True, help="e.g. recruiter screen, technical 1, onsite, HR")
    add.add_argument("--scheduled-at", required=True,
                     help="YYYY-MM-DDTHH:MM, optional Z or +05:30 (no offset = local time)")
    add.add_argument("--notes")
    add.add_argument("--actor", default="user", help="user or skill:<name>")
    add.set_defaults(func=cmd_add)

    list_ = verbs.add_parser("list", help="list interviews, soonest first")
    list_.add_argument("--upcoming", action="store_true", help="only interviews from now on")
    list_.add_argument("--application", type=int, help="only this application")
    list_.set_defaults(func=cmd_list)

    note = verbs.add_parser("note", help="record questions, notes, feedback and outcome")
    note.add_argument("id", type=int, help="interview id")
    note.add_argument("--questions", help="JSON list of questions (strings or objects), or - for stdin")
    note.add_argument("--notes")
    note.add_argument("--feedback")
    note.add_argument("--outcome", choices=OUTCOMES)
    note.add_argument("--actor", default="user", help="user or skill:<name>")
    note.set_defaults(func=cmd_note)


# --------------------------------------------------------------------------- helpers


def parse_when(raw: str) -> str:
    """Parse a date-time and return it as UTC text such as 2026-03-02T04:30:00Z."""
    text = (raw or "").strip()
    if len(text) <= len("YYYY-MM-DD"):
        raise ValidationError("--scheduled-at needs a date and a time, e.g. 2026-03-02T10:00+05:30")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text.replace(" ", "T", 1))
    except ValueError as exc:
        raise ValidationError(f"--scheduled-at is not an ISO date-time: {raw!r}") from exc
    if moment.tzinfo is None:
        moment = moment.astimezone()
    utc = moment.astimezone(timezone.utc).replace(microsecond=0)
    return utc.isoformat().replace("+00:00", "Z")


def parse_questions(raw: str | None) -> list[Any] | None:
    """Decode --questions into a list of non-empty strings or objects."""
    if raw is None:
        return None
    text = read_text_arg(STDIN_MARK, "questions") if raw == STDIN_MARK else raw
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"--questions is not valid JSON: {exc}") from exc
    if not isinstance(value, list):
        raise ValidationError("--questions must be a JSON list")
    for item in value:
        valid = (isinstance(item, str) and item.strip()) or (isinstance(item, dict) and item)
        if not valid:
            raise ValidationError("each question must be a non-empty string or object")
    return value


def _decode(row: dict) -> dict:
    questions = db.loads(row.pop("questions_json", None), default=[])
    return {**row, "questions": questions}


# --------------------------------------------------------------------------- verbs


def cmd_add(args) -> Result:
    scheduled = parse_when(args.scheduled_at)
    stage = (args.stage or "").strip()
    if not stage:
        raise ValidationError("--stage cannot be empty")
    audit.validate_actor(args.actor)
    conn = db.connect()
    try:
        if db.get("applications", args.application, conn=conn) is None:
            raise ValidationError(f"application {args.application} does not exist")
        values = {"application_id": args.application, "stage": stage,
                  "scheduled_at": scheduled, "notes": args.notes, "questions_json": []}
        interview_id = db.insert("interviews", values, conn=conn)
        audit.log("interview.add", f"interviews/{interview_id}", actor=args.actor,
                  details={"application_id": args.application, "stage": stage}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    row = _decode(db.get("interviews", interview_id))
    return Result(data=row, text=f"Added interview {interview_id} ({stage}) at {scheduled}.")


def cmd_list(args) -> Result:
    clauses, params = [], []
    if args.upcoming:
        clauses.append("i.scheduled_at >= ?")
        params.append(db.utc_now())
    if args.application is not None:
        clauses.append("i.application_id = ?")
        params.append(args.application)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.query(f"{LIST_SQL} {where} ORDER BY i.scheduled_at, i.id", params)
    items = [_decode(row) for row in rows]
    return Result(data=items, text=_render_list(items, args.upcoming))


def _render_list(items: list[dict], upcoming: bool) -> str:
    if not items:
        return "No upcoming interviews." if upcoming else "No interviews recorded yet."
    lines = []
    for item in items:
        who = " - ".join(part for part in (item.get("company"), item.get("title")) if part) or "-"
        lines.append(f"{item['id']:>4}  {item['scheduled_at'] or '-':<20}  {item['stage'] or '-':<18} "
                     f"{who}  [{item['outcome'] or 'pending'}]")
    return "\n".join(lines)


def cmd_note(args) -> Result:
    questions = parse_questions(args.questions)
    audit.validate_actor(args.actor)
    conn = db.connect()
    try:
        current = db.get("interviews", args.id, conn=conn)
        if current is None:
            raise ValidationError(f"interview {args.id} does not exist")
        changes = _note_changes(args, current, questions)
        if not changes:
            raise ValidationError("nothing to record: give --questions, --notes, --feedback or --outcome")
        db.update("interviews", args.id, changes, conn=conn)
        audit.log("interview.note", f"interviews/{args.id}", actor=args.actor,
                  details={"fields": sorted(changes), "outcome": args.outcome}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    row = _decode(db.get("interviews", args.id))
    return Result(data=row, text=f"Updated interview {args.id}: {', '.join(sorted(changes))}.")


def _note_changes(args, current: dict, questions: list[Any] | None) -> dict[str, Any]:
    """Questions are appended to the stored list; other fields are replaced."""
    changes: dict[str, Any] = {}
    if questions is not None:
        changes["questions_json"] = db.loads(current.get("questions_json"), default=[]) + questions
    for field in ("notes", "feedback", "outcome"):
        value = getattr(args, field)
        if value is not None:
            changes[field] = value
    return changes
