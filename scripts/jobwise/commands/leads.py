"""`leads` group: company hiring contacts found on the web, and templated outreach to them.

Verbs:
* `leads add --file PATH|- [--source TEXT]` - import JSON or CSV records as one run;
  each record is added, a duplicate (of an earlier run) or rejected (with the reason).
* `leads runs [--limit N]` - the import runs, newest first.
* `leads list [--run N | --new] [--status S]` - saved contacts with company details.
* `leads export [--run N | --since DATE] [--format csv|xlsx] [--out PATH]` - the records a
  run added (default: the latest run), into <workspace>/exports.
* `leads draft --template FILE [--limit N] [--role R] ...` - one personalised message per
  eligible contact (daily cap 50), each with an opt-out line.
* `leads batch [ID]`, `leads sent ID...`, `leads skip ID...` - review and record drafts.
* `leads optout CONTACT`, `leads bounced CONTACT` - never write to them again.

Only company-published role addresses with a source URL are stored (references/safety.md
rule 4, see jobwise/leads/validate.py). Jobwise never sends email: the user sends each
message and `leads sent` records it (rule 5).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .. import audit, db, deps
from ..cli import group_parser
from ..io_utils import read_text_arg
from ..leads import export, outreach, store
from ..output import LockedFileError, Result, UsageError, ValidationError
from ..tracker import dates

MAX_RECORDS = 1000
CONTACT_STATUSES = ("active", "opted_out", "bounced")
FORMATS = ("csv", "xlsx")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "leads", "company hiring contacts and templated outreach")
    add = verbs.add_parser("add", help="import company hiring-contact records (JSON or CSV) as one run")
    add.add_argument("--file", required=True, help="a .json or .csv file, or - for JSON on stdin")
    add.add_argument("--source", help="what was searched, e.g. 'backend engineer Bengaluru'")
    add.set_defaults(func=cmd_add)
    runs = verbs.add_parser("runs", help="list import runs, newest first")
    runs.add_argument("--limit", type=int, default=20)
    runs.set_defaults(func=cmd_runs)
    list_ = verbs.add_parser("list", help="list saved contacts with company details")
    which = list_.add_mutually_exclusive_group()
    which.add_argument("--run", type=int, help="only contacts this run added")
    which.add_argument("--new", action="store_true", help="only contacts the latest run added")
    list_.add_argument("--status", choices=CONTACT_STATUSES)
    list_.set_defaults(func=cmd_list)
    _register_export(verbs)
    _register_outreach(verbs)


def _register_export(verbs) -> None:
    exp = verbs.add_parser("export", help="write the records a run added (default: latest) as csv or xlsx")
    which = exp.add_mutually_exclusive_group()
    which.add_argument("--run", type=int, help="records this run added")
    which.add_argument("--since", type=_date_arg, help="records added on or after this date (YYYY-MM-DD)")
    exp.add_argument("--format", choices=FORMATS, default="csv")
    exp.add_argument("--out", metavar="PATH", help="target file (default: <workspace>/exports/leads-...)")
    exp.set_defaults(func=cmd_export)


def _register_outreach(verbs) -> None:
    draft = verbs.add_parser("draft", help="render one personalised message per eligible contact")
    draft.add_argument("--template", required=True, help="UTF-8 text file; must use {company}")
    draft.add_argument("--limit", type=int, default=outreach.DEFAULT_LIMIT,
                       help=f"most messages (1-{outreach.MAX_PER_DAY}, default {outreach.DEFAULT_LIMIT})")
    draft.add_argument("--role", help="fills {role} (default: the company's hiring_roles)")
    draft.add_argument("--subject", help="subject template (default: the template's Subject: line)")
    draft.add_argument("--candidate-name", help="fills {candidate_name} (default: profile identity.name)")
    draft.add_argument("--sender-line", help="fills {sender_line}, e.g. a signature line")
    draft.set_defaults(func=cmd_draft)
    batch = verbs.add_parser("batch", help="show an outreach batch and its messages (default: latest)")
    batch.add_argument("id", type=int, nargs="?")
    batch.set_defaults(func=cmd_batch)
    sent = verbs.add_parser("sent", help="record messages the user sent themselves")
    sent.add_argument("ids", type=int, nargs="+", metavar="MESSAGE_ID")
    sent.set_defaults(func=cmd_sent)
    skip = verbs.add_parser("skip", help="drop drafted messages the user will not send")
    skip.add_argument("ids", type=int, nargs="+", metavar="MESSAGE_ID")
    skip.add_argument("--reason")
    skip.set_defaults(func=cmd_skip)
    for verb, help_text in (("optout", "the company asked not to be contacted: never write again"),
                            ("bounced", "the address bounced: never write to it again")):
        parser = verbs.add_parser(verb, help=help_text)
        parser.add_argument("contact", help="contact id or email address")
        parser.set_defaults(func=cmd_suppress, suppress_status="opted_out" if verb == "optout" else "bounced")


def _date_arg(text: str) -> str:
    try:
        return dates.parse_date(text, field="date") or ""
    except ValidationError as exc:
        raise argparse.ArgumentTypeError(exc.message) from exc


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# ----------------------------------------------------------------------- add


def _parse_records(text: str, spec: str) -> list:
    stripped = text.strip()
    if not stripped:
        raise ValidationError("the records file is empty")
    if spec.lower().endswith(".csv") or not stripped.startswith(("[", "{")):
        return [dict(row) for row in csv.DictReader(io.StringIO(stripped))]
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"records file is not valid JSON: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("records", data.get("companies"))
    if not isinstance(data, list):
        raise ValidationError('give a JSON list of records, or {"records": [...]}')
    return data


def _record_line(item: dict) -> str:
    who = f"{item.get('company') or '?'} <{item.get('email') or '?'}>"
    if item["outcome"] == "duplicate":
        return f"  #{item['index']} duplicate {who}: first saved by run {item['run_id']} on {item['run_date']}"
    if item["outcome"] == "rejected":
        return f"  #{item['index']} rejected {who}: {item['reason']}"
    return f"  #{item['index']} added {who} (contact {item['contact_id']})"


def cmd_add(args) -> Result:
    records = _parse_records(read_text_arg(args.file, "records"), args.file)
    if len(records) > MAX_RECORDS:
        raise ValidationError(f"{len(records)} records; import at most {MAX_RECORDS} at a time")
    source = " ".join((args.source or "").split())[:200] or None
    input_file = None if args.file == "-" else str(Path(args.file).expanduser())
    with _connection() as conn:
        data = store.import_records(conn, records, source=source, input_file=input_file)
    run = data["run"]
    head = (f"Run {run['id']}: {run['received']} received, {run['added']} added, "
            f"{run['duplicates']} duplicates, {run['rejected']} rejected.")
    return Result(data=data, text="\n".join([head, *(_record_line(i) for i in data["records"])]))


# ------------------------------------------------------------- runs and list


def cmd_runs(args) -> Result:
    if args.limit < 1:
        raise UsageError("--limit must be at least 1")
    with _connection() as conn:
        rows = store.runs(conn, args.limit)
    lines = [f"{r['id']:>4}  {dates.local_date(r['started_at'])}  +{r['added']} new, {r['duplicates']} dup, "
             f"{r['rejected']} rejected  {r['source'] or ''}".rstrip() for r in rows]
    return Result(data=rows, text="\n".join(lines) if lines else "No leads runs yet.")


def _contact_line(row: dict) -> str:
    return (f"{row['id']:>4}  {row['company']}  <{row['email']}>  [{row['status']}]  "
            f"run {row['run_id']}  {row['hiring_roles'] or ''}").rstrip()


def cmd_list(args) -> Result:
    with _connection() as conn:
        run_id = store.get_run(conn)["id"] if args.new else args.run
        if run_id is not None:
            store.get_run(conn, run_id)
        rows = store.contacts(conn, run_id=run_id, status=args.status)
    lines = [_contact_line(row) for row in rows]
    return Result(data=rows, text="\n".join(lines) if lines else "No saved contacts match.")


# -------------------------------------------------------------------- export


def cmd_export(args) -> Result:
    if args.format == "xlsx":
        deps.require("openpyxl")
    with _connection() as conn:
        run_id = None if args.since else store.get_run(conn, args.run)["id"]
        rows = store.contacts(conn, run_id=run_id, since=args.since or None)
    scope = {"run_id": run_id, "since": args.since or None}
    if not rows:
        what = f"since {args.since}" if args.since else f"by run {run_id}"
        return Result(data={**scope, "path": None, "rows": 0}, text=f"No new records added {what}; nothing exported.")
    path = Path(args.out).expanduser() if args.out else export.default_path(args.format, **scope)
    writer = export.write_xlsx if args.format == "xlsx" else export.write_csv
    try:
        saved = writer(path, rows)
    except LockedFileError as exc:
        audit.log("leads.export", str(path), result="locked", details={**scope, "rows": len(rows)})
        raise
    audit.log("leads.export", str(saved), details={**scope, "format": args.format, "rows": len(rows)})
    return Result(data={**scope, "path": str(saved), "rows": len(rows)},
                  text=f"Exported {len(rows)} new records to {saved}.")


# ------------------------------------------------------------------ outreach


def _message_text(message: dict) -> str:
    return (f"--- message {message['id']} to {message['to']} ({message['company']}) [{message['status']}]\n"
            f"Subject: {message['subject']}\n\n{message['body']}")


def cmd_draft(args) -> Result:
    if not 1 <= args.limit <= outreach.MAX_PER_DAY:
        raise UsageError(f"--limit must be between 1 and {outreach.MAX_PER_DAY}")
    template = outreach.parse_template(read_text_arg(args.template, "template"), args.subject)
    role = " ".join((args.role or "").split()) or None
    with _connection() as conn:
        sender = outreach.sender_values(conn, template, args.candidate_name, args.sender_line)
        data = outreach.draft(conn, template, limit=args.limit, role=role, sender=sender,
                              template_name=Path(args.template).name)
    cap = data["cap"]
    if not data["batch"]:
        return Result(data=data, text="No contacts to write to: every saved address was already drafted, "
                                      "emailed, suppressed or its company was emailed in the last 90 days.")
    head = (f"Batch {data['batch']['id']}: {len(data['messages'])} drafts ({cap['used']}/{cap['cap']} today). "
            "Nothing was sent.")
    skipped = [f"  skipped {s['email']}: {s['reason']}" for s in data["skipped"]]
    return Result(data=data, text="\n\n".join([head, *skipped, *(_message_text(m) for m in data["messages"])]))


def cmd_batch(args) -> Result:
    with _connection() as conn:
        data = outreach.batch_messages(conn, args.id)
    head = (f"Batch {data['batch']['id']} ({data['batch']['status']}), {data['batch']['local_date']}. "
            "Jobwise never sends: the user sends each message, then 'leads sent <id>'.")
    return Result(data=data, text="\n\n".join([head, *(_message_text(m) for m in data["messages"])]))


def _set_status(ids: list[int], status: str, reason: str | None = None) -> Result:
    with _connection() as conn:
        results = outreach.set_messages(conn, ids, status, reason)
    changed = sum(1 for item in results if item["changed"])
    return Result(data=results, text=f"{changed} message(s) marked {status}; "
                                     f"{len(results) - changed} already {status}.")


def cmd_sent(args) -> Result:
    return _set_status(args.ids, "sent")


def cmd_skip(args) -> Result:
    return _set_status(args.ids, "skipped", " ".join((args.reason or "").split()) or None)


def cmd_suppress(args) -> Result:
    with _connection() as conn:
        data = outreach.suppress(conn, store.find_contact(conn, args.contact), args.suppress_status)
    return Result(data=data, text=f"{data['email']} is {data['status']}: it will never be selected again "
                                  f"({data['skipped_drafts']} pending draft(s) skipped).")
