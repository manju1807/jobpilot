"""Audit trail: rows in audit_events plus <workspace>/audit/audit.jsonl.

Every CLI write logs one event. Actors are `user`, `skill:<name>`, `agent:<name>`
or `hook`; approval is `user`, `none` or `n/a` (architecture.md section 8).
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from . import db, paths
from .output import ValidationError

APPROVALS = ("user", "none", "n/a")
_ACTOR_RE = re.compile(r"^(user|hook|(skill|agent):[a-z0-9][a-z0-9\-]*)$")


def validate_actor(actor: str) -> str:
    if not _ACTOR_RE.match(actor or ""):
        raise ValidationError(
            f"invalid actor {actor!r}: use user, hook, skill:<name> or agent:<name>"
        )
    return actor


def log(
    action: str,
    target: str | None = None,
    *,
    actor: str = "user",
    approval: str = "n/a",
    result: str = "ok",
    details: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> int:
    """Record an audit event in the database and the JSONL file; return its id."""
    if not action:
        raise ValidationError("audit action is required")
    if approval not in APPROVALS:
        raise ValidationError(f"invalid approval {approval!r}: use one of {', '.join(APPROVALS)}")
    validate_actor(actor)
    event = {
        "ts": db.utc_now(),
        "actor": actor,
        "action": action,
        "target": target,
        "approval": approval,
        "result": result,
        "details_json": json.dumps(details, ensure_ascii=False) if details is not None else None,
    }
    event_id = db.insert("audit_events", event, conn=conn)
    _append_jsonl(event_id, event, details)
    return event_id


def _append_jsonl(event_id: int, event: dict[str, Any], details: dict[str, Any] | None) -> None:
    line = {key: value for key, value in event.items() if key != "details_json"}
    line = {"id": event_id, **line, "details": details}
    path = paths.audit_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")


def list_events(limit: int = 50, *, conn: sqlite3.Connection | None = None) -> list[dict]:
    """Return the newest events first, with details decoded."""
    if limit < 1:
        raise ValidationError("limit must be at least 1")
    rows = db.query(
        "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (int(limit),), conn=conn
    )
    events = []
    for row in rows:
        details = db.loads(row.pop("details_json"))
        events.append({**row, "details": details})
    return events
