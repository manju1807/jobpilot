"""Autopilot's files in the state dir: the user's typed approval, the guard session and
the apply session. The database is the record; these files only mirror it for hooks.

* ``autopilot-approval.json``: written by the UserPromptSubmit hook when the user types
  "yes, apply batch N"; ``consume_approval`` accepts it once, within 30 minutes.
* ``autopilot-session.json`` and ``autopilot-page.json``: what the browser guard reads
  (see ``security/autopilot_gate.py``).
* ``apply-session.json``: the same file as ``browser session start``. Autopilot marks the
  one it writes with ``autopilot_batch`` and only removes a file carrying its own mark,
  so a session the user started by hand survives.

Callers write these files only after the database transaction has committed.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .. import paths
from ..fsutil import write_json_atomic
from ..output import ValidationError
from ..security import autopilot_gate

APPLY_SESSION_FILE = "apply-session.json"
APPROVAL_MAX_AGE = timedelta(minutes=30)
APPROVAL_PHRASE = "yes, apply batch {id}"


def _path(name: str) -> Path:
    return paths.state_dir() / name


def _read(name: str) -> Any:
    try:
        return json.loads(_path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def consume_approval(batch_id: int) -> None:
    """Accept the user's typed approval for ``batch_id`` once; raise when there is none."""
    data = _read(autopilot_gate.APPROVAL_FILE)
    _path(autopilot_gate.APPROVAL_FILE).unlink(missing_ok=True)
    phrase = APPROVAL_PHRASE.format(id=batch_id)
    if not isinstance(data, dict) or data.get("batch_id") != batch_id:
        raise ValidationError(f"batch {batch_id} is not approved: the user must type '{phrase}' in the chat")
    try:
        at = datetime.fromisoformat(str(data.get("at")))
    except ValueError as exc:
        raise ValidationError(f"batch {batch_id} approval is unreadable: ask the user to type '{phrase}' again") from exc
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if not timedelta(0) <= datetime.now(timezone.utc) - at <= APPROVAL_MAX_AGE:
        raise ValidationError(f"batch {batch_id} approval is older than 30 minutes: ask the user to type '{phrase}' again")


def session_batch() -> int | None:
    data = _read(autopilot_gate.SESSION_FILE)
    return data.get("batch_id") if isinstance(data, dict) else None


def write_session(batch: dict, current: dict | None) -> None:
    write_json_atomic(_path(autopilot_gate.SESSION_FILE),
                      {"batch_id": batch["id"], "expires_at": batch["expires_at"], "current": current})
    _path(autopilot_gate.PAGE_FILE).unlink(missing_ok=True)


def start_apply_session(batch: dict) -> None:
    """Widen the guard to every browser MCP for the batch. A session the user started by
    hand is extended if needed but stays theirs (no ``autopilot_batch`` mark)."""
    own = _read(APPLY_SESSION_FILE)
    expires = datetime.fromisoformat(batch["expires_at"].replace("Z", "+00:00"))
    if isinstance(own, dict) and "autopilot_batch" not in own:
        try:
            theirs = datetime.fromisoformat(str(own.get("expires_at")))
            theirs = theirs if theirs.tzinfo else theirs.replace(tzinfo=timezone.utc)
        except ValueError:
            theirs = expires
        write_json_atomic(_path(APPLY_SESSION_FILE), {**own, "expires_at": max(theirs, expires).isoformat()})
        return
    write_json_atomic(_path(APPLY_SESSION_FILE), {"expires_at": expires.isoformat(), "autopilot_batch": batch["id"]})


def clear(batch_id: int) -> None:
    """Remove the files that belong to ``batch_id``; files of another batch stay."""
    if session_batch() == batch_id:
        for name in (autopilot_gate.SESSION_FILE, autopilot_gate.PAGE_FILE):
            _path(name).unlink(missing_ok=True)
    apply_session = _read(APPLY_SESSION_FILE)
    if isinstance(apply_session, dict) and apply_session.get("autopilot_batch") == batch_id:
        _path(APPLY_SESSION_FILE).unlink(missing_ok=True)


def clear_all() -> None:
    """Remove every Autopilot file (used when the user switches back to safe mode)."""
    for name in (autopilot_gate.SESSION_FILE, autopilot_gate.PAGE_FILE, autopilot_gate.APPROVAL_FILE):
        _path(name).unlink(missing_ok=True)
    apply_session = _read(APPLY_SESSION_FILE)
    if isinstance(apply_session, dict) and "autopilot_batch" in apply_session:
        _path(APPLY_SESSION_FILE).unlink(missing_ok=True)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()
