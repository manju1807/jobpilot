"""`audit list [--limit]` and `audit log --action --target [--approval] [--details json]`."""

from __future__ import annotations

import json

from .. import audit as audit_trail
from ..cli import group_parser
from ..output import Result, ValidationError

DEFAULT_LIMIT = 50


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "audit", "read or append the audit trail")
    list_ = verbs.add_parser("list", help="show recent audit events, newest first")
    list_.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    list_.set_defaults(func=cmd_list)

    log = verbs.add_parser("log", help="record an audit event")
    log.add_argument("--action", required=True)
    log.add_argument("--target", required=True)
    log.add_argument("--approval", choices=audit_trail.APPROVALS, default="n/a")
    log.add_argument("--actor", default="user", help="user, hook, skill:<name> or agent:<name>")
    log.add_argument("--result", default="ok")
    log.add_argument("--details", help="JSON object with extra details")
    log.set_defaults(func=cmd_log)


def cmd_list(args) -> Result:
    events = audit_trail.list_events(args.limit)
    lines = [
        f"{e['id']:>5}  {e['ts']}  {e['actor']:<18} {e['action']:<20} {e['target'] or '-'}"
        f"  [{e['approval']}] {e['result'] or ''}".rstrip()
        for e in events
    ]
    return Result(data=events, text="\n".join(lines) if lines else "No audit events yet.")


def _parse_details(raw: str | None) -> dict | None:
    if raw is None:
        return None
    try:
        details = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"--details is not valid JSON: {exc}") from exc
    if not isinstance(details, dict):
        raise ValidationError("--details must be a JSON object")
    return details


def cmd_log(args) -> Result:
    details = _parse_details(args.details)
    event_id = audit_trail.log(
        args.action,
        args.target,
        actor=args.actor,
        approval=args.approval,
        result=args.result,
        details=details,
    )
    return Result(data={"id": event_id}, text=f"Logged audit event {event_id}.")
