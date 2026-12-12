"""`app` group: add, update, list, stats, export and import applications (package D)."""

from __future__ import annotations

import argparse
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .. import audit, backup, db, deps
from ..cli import group_parser
from ..output import LockedFileError, Result, UsageError, ValidationError
from ..tracker import analytics, atomic, csv_io, dates, ics, importer, layout, store, xlsx


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "app", "track job applications")
    _register_add(verbs)
    _register_update(verbs)

    list_ = verbs.add_parser("list", help="list applications")
    list_.add_argument("--status", type=_status_arg)
    list_.add_argument("--due", action="store_true", help="follow-ups due today or earlier (Applied/Viewed)")
    list_.set_defaults(func=cmd_list)

    stats = verbs.add_parser("stats", help="funnel, response rate and interviews per week")
    stats.add_argument("--since", type=_date_arg, help="only applications from this date (YYYY-MM-DD)")
    stats.set_defaults(func=cmd_stats)

    for verb, help_text, func in (
        ("export", "write the tracker as xlsx or csv, or follow-ups and interviews as ics", cmd_export),
        ("import", "read an xlsx or csv tracker into Jobwise", cmd_import),
    ):
        parser = verbs.add_parser(verb, help=help_text)
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--xlsx", metavar="PATH")
        target.add_argument("--csv", metavar="PATH")
        if verb == "export":
            target.add_argument("--ics", metavar="PATH",
                                help="iCalendar file of follow-up reminders and upcoming interviews")
        parser.set_defaults(func=func)


def _register_add(verbs) -> None:
    add = verbs.add_parser("add", help="log an application for a saved job")
    add.add_argument("--job", type=int, required=True, help="job id")
    add.add_argument("--channel", required=True, choices=layout.CHANNELS)
    add.add_argument("--status", type=_status_arg, default="applied")
    add.add_argument("--date", type=_date_arg, help="date applied (default: today)")
    add.add_argument("--resume", type=int, help="resume id used")
    add.add_argument("--follow-up", type=_date_arg, help="follow-up date (default: date + 7 days)")
    add.add_argument("--notes")
    add.add_argument("--override-reason", help="why you apply although the fit band is below the threshold")
    add.set_defaults(func=cmd_add)


def _register_update(verbs) -> None:
    update = verbs.add_parser("update", help="change an application's status, notes or follow-up")
    update.add_argument("id", type=int)
    update.add_argument("--status", type=_status_arg)
    update.add_argument("--notes", help="replaces the stored notes")
    update.add_argument("--follow-up", type=_date_arg)
    update.add_argument("--override-reason",
                        help="the user's reason for applying although the job is below the fit "
                             "threshold or not assessed (stored on the application)")
    update.set_defaults(func=cmd_update)


def _status_arg(text: str) -> str:
    try:
        status = layout.status_from_text(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"{exc}; use one of {', '.join(layout.STATUSES)}"
        ) from exc
    if status is None:
        raise argparse.ArgumentTypeError("status is empty")
    return status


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


def _row_line(app: dict) -> str:
    return (
        f"{app['id']:>4}  {app['date_applied'] or '-':<10}  "
        f"{layout.STATUS_LABELS.get(app['status'], app['status']):<11} "
        f"{(app['company'] or '?')[:24]:<24} {(app['title'] or '?')[:32]:<32} "
        f"{layout.channel_label(app['channel']) or '-':<12} follow-up {app['follow_up_date'] or '-'}"
    )


def _with_warnings(text: str, warnings: list[str]) -> str:
    return "\n".join([text, *(f"warning: {item}" for item in warnings)])


# --------------------------------------------------------------------------- verbs


def cmd_add(args) -> Result:
    values = {
        "job_id": args.job,
        "channel": args.channel,
        "status": args.status,
        "date_applied": args.date or None,
        "resume_id": args.resume,
        "follow_up_date": args.follow_up or None,
        "notes": args.notes,
        "override_reason": args.override_reason,
    }
    with _connection() as conn:
        result = store.add_application(conn, values)
    app = result["application"]
    text = (
        f"Logged application {app['id']}: {app['company'] or '?'} - {app['title'] or '?'} "
        f"({layout.STATUS_LABELS[app['status']]}, follow-up {app['follow_up_date'] or '-'})."
    )
    return Result(data=result, text=_with_warnings(text, result["warnings"]))


def cmd_update(args) -> Result:
    reason = (args.override_reason or "").strip() or None
    changes = {"status": args.status, "notes": args.notes, "follow_up_date": args.follow_up or None,
               "override_reason": reason}
    if all(value is None for value in changes.values()):
        raise UsageError("nothing to update: pass --status, --notes, --follow-up or --override-reason")
    with _connection() as conn:
        result = store.update_application(conn, args.id, changes)
    app = result["application"]
    text = f"Updated application {app['id']}: {layout.STATUS_LABELS[app['status']]}."
    return Result(data=result, text=_with_warnings(text, result["warnings"]))


def cmd_list(args) -> Result:
    with _connection() as conn:
        apps = store.list_applications(conn, status=args.status, due=args.due)
    if not apps:
        empty = "No follow-ups due." if args.due else "No applications."
        return Result(data=apps, text=empty)
    return Result(data=apps, text="\n".join(_row_line(app) for app in apps))


def cmd_stats(args) -> Result:
    with _connection() as conn:
        data = analytics.stats(conn, args.since or None)
    return Result(data=data, text=analytics.stats_text(data))


def _target(args) -> tuple[str, str]:
    if getattr(args, "ics", None):
        return "ics", args.ics
    return ("xlsx", args.xlsx) if args.xlsx else ("csv", args.csv)


def _export_ics(path: str) -> Result:
    now = datetime.now(timezone.utc)
    with _connection() as conn:
        follow_ups, interviews = ics.fetch_events(conn, now)
    text = ics.build_calendar(follow_ups, interviews, now)
    counts = {"events": len(follow_ups) + len(interviews),
              "follow_ups": len(follow_ups), "interviews": len(interviews)}
    target = str(Path(path).expanduser())
    try:
        saved = atomic.save(path, lambda tmp: tmp.write_bytes(text.encode("utf-8")), data=counts)
    except LockedFileError as exc:
        audit.log("app.export", target, result="locked",
                  details={"format": "ics", **counts, "saved_to": (exc.data or {}).get("path")})
        raise
    audit.log("app.export", target, details={"format": "ics", **counts, "saved_to": str(saved)})
    summary = (f"Exported {counts['events']} calendar events ({counts['follow_ups']} follow-ups, "
               f"{counts['interviews']} interviews) to {saved}.")
    return Result(data={"path": str(saved), **counts}, text=summary)


def cmd_export(args) -> Result:
    kind, path = _target(args)
    if kind == "ics":
        return _export_ics(path)
    if kind == "xlsx":
        deps.require("openpyxl")
    with _connection() as conn:
        rows = store.export_rows(conn)
    writer = xlsx.write_tracker if kind == "xlsx" else csv_io.write_tracker
    target = str(Path(path).expanduser())
    try:
        result = writer(path, rows)
    except LockedFileError as exc:
        audit.log("app.export", target, result="locked",
                  details={"format": kind, "rows": len(rows), "saved_to": (exc.data or {}).get("path")})
        raise
    audit.log("app.export", target, details={"format": kind, "rows": len(rows), "saved_to": result["path"]})
    text = (
        f"Exported {result['rows']} applications to {result['path']}. "
        "This file is regenerated on every export: change statuses in Jobwise or re-import it."
    )
    return Result(data=result, text=text)


def cmd_import(args) -> Result:
    kind, path = _target(args)
    if kind == "xlsx":
        deps.require("openpyxl")
    rows = xlsx.read_tracker(path) if kind == "xlsx" else csv_io.read_tracker(path)
    db.connect().close()  # exit 4 before the backup when not initialised
    saved_to = backup.before_bulk_change("app-import") if rows else None
    with _connection() as conn:
        result = {**importer.import_rows(conn, rows, str(Path(path).expanduser())), "backup": saved_to}
    text = (
        f"Imported {path}: {result['created']} created, {result['updated']} updated, "
        f"{result['unchanged']} unchanged, {result['skipped']} skipped."
    )
    details = [f"  row {item['row']}: {item['reason']}" for item in result["skipped_rows"]]
    return Result(data=result, text="\n".join([text, *details]))
