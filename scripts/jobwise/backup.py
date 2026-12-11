"""Database backups: a copy of jobwise.db before every bulk change.

Bulk commands (job import, job dedup, profile import-resume / import-extension, app
import) call `before_bulk_change(reason)` before they write. Copies use SQLite's online
backup API, so they are consistent even in WAL mode, and go to
`<workspace>/backups/jobwise-<UTC time>-<reason>.db`. Only the newest KEEP_BACKUPS stay.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import paths
from .output import ValidationError

BACKUP_FOLDER = "backups"
KEEP_BACKUPS = 10
PREFIX = "jobwise-"
SUFFIX = ".db"
_REASON_RE = re.compile(r"[^a-z0-9]+")
_NAME_RE = re.compile(r"^jobwise-\d{8}T\d{6}\d{6}Z-[a-z0-9-]{1,40}\.db$")


def backup_dir() -> Path:
    return paths.workspace_dir() / BACKUP_FOLDER


def _slug(reason: str) -> str:
    return _REASON_RE.sub("-", reason.lower()).strip("-")[:40] or "manual"


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def create(reason: str = "manual", *, prune_after: bool = True) -> Path | None:
    """Copy the database; returns the backup path, or None when there is no database yet."""
    source = paths.db_path()
    if not source.exists():
        return None
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{PREFIX}{_stamp()}-{_slug(reason)}{SUFFIX}"
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    if prune_after:
        prune()
    return target


def before_bulk_change(reason: str) -> str | None:
    """Back up before a bulk write; returns the path as text for the command's output."""
    path = create(reason)
    return str(path) if path else None


def list_backups() -> list[dict]:
    folder = backup_dir()
    if not folder.is_dir():
        return []
    files = sorted((p for p in folder.iterdir() if p.is_file() and _NAME_RE.match(p.name)), reverse=True)
    return [{"name": p.name, "path": str(p), "bytes": p.stat().st_size} for p in files]


def prune(keep: int = KEEP_BACKUPS) -> list[str]:
    removed = []
    for entry in list_backups()[keep:]:
        Path(entry["path"]).unlink(missing_ok=True)
        removed.append(entry["name"])
    return removed


def resolve(name: str) -> Path:
    """A backup by file name; only names this module wrote, inside the backup folder."""
    if not _NAME_RE.match(name or ""):
        raise ValidationError(f"not a Jobwise backup name: {name!r}; see 'backup list'")
    path = backup_dir() / name
    if not path.is_file():
        raise ValidationError(f"backup not found: {name}; see 'backup list'")
    return path


def restore(name: str) -> dict:
    """Replace the database with a backup, after backing up the current one."""
    chosen = resolve(name)
    target = paths.db_path()
    handle, staged_name = tempfile.mkstemp(prefix=".restore-", suffix=SUFFIX, dir=target.parent)
    os.close(handle)
    staged = Path(staged_name)
    try:
        shutil.copyfile(chosen, staged)  # staged before the safety copy, which may prune old backups
        safety = create("pre-restore", prune_after=False)
        for extra in (target.with_name(target.name + "-wal"), target.with_name(target.name + "-shm")):
            extra.unlink(missing_ok=True)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    prune()
    return {"restored": chosen.name, "previous_saved_as": safety and safety.name}
