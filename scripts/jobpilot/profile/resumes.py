"""Resume registration: copy into the workspace (never overwriting) and record a row.

Originals are preserved (references/safety.md rule 7): a file outside the workspace is
copied into `resumes/<kind>/` under a new name when the name is taken; a file already
inside the workspace is registered where it is. Registering the same content twice
returns the existing row.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from .. import db, paths
from ..output import ValidationError
from . import text as doc_text

KINDS = ("original", "tailored")


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def _free_name(folder: Path, name: str) -> Path:
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    index = 2
    while target.exists():
        target = folder / f"{stem}-{index}{suffix}"
        index += 1
    return target


def stored_copy(source: Path, kind: str, sha: str) -> Path:
    """Return a workspace path holding the file, copying it in when needed."""
    workspace = paths.workspace_dir()
    if _inside(source, workspace):
        return source.resolve()
    folder = workspace / "resumes" / kind
    folder.mkdir(parents=True, exist_ok=True)
    same = folder / source.name
    if same.exists() and doc_text.sha256_file(same) == sha:
        return same.resolve()
    target = _free_name(folder, source.name)
    shutil.copy2(source, target)
    return target.resolve()


def find_by_sha(conn: sqlite3.Connection, sha: str, kind: str) -> dict | None:
    rows = db.query("SELECT * FROM resumes WHERE sha256 = ? AND kind = ? ORDER BY id LIMIT 1",
                    (sha, kind), conn=conn)
    return rows[0] if rows else None


def register(conn: sqlite3.Connection, path: str, *, label: str | None = None, kind: str = "original",
             parent_id: int | None = None, job_id: int | None = None) -> tuple[dict, bool]:
    """Register a resume file; return (row, created)."""
    if kind not in KINDS:
        raise ValidationError(f"kind must be one of {', '.join(KINDS)}")
    source = doc_text.check_path(path)
    if kind == "tailored" and parent_id is None:
        raise ValidationError("a tailored resume needs --parent <original resume id>")
    if parent_id is not None and db.get("resumes", parent_id, conn=conn) is None:
        raise ValidationError(f"no resume with id {parent_id}")
    if job_id is not None and db.get("jobs", job_id, conn=conn) is None:
        raise ValidationError(f"no job with id {job_id}")
    sha = doc_text.sha256_file(source)
    existing = find_by_sha(conn, sha, kind)
    if existing and existing["parent_id"] == parent_id and existing["job_id"] == job_id:
        return existing, False
    stored = stored_copy(source, kind, sha)
    row = {"label": label or source.stem, "kind": kind, "path": str(stored), "sha256": sha,
           "parent_id": parent_id, "job_id": job_id}
    row_id = db.insert("resumes", row, conn=conn)
    return db.get("resumes", row_id, conn=conn), True


def resolve(conn: sqlite3.Connection | None, ref: str) -> tuple[str, dict | None]:
    """A resume id or a file path -> (path, row or None)."""
    if ref.isdigit() and conn is not None:
        row = db.get("resumes", int(ref), conn=conn)
        if row is None:
            raise ValidationError(f"no resume with id {ref}")
        return row["path"], row
    if ref.isdigit() and not Path(ref).exists():
        raise ValidationError(f"no resume with id {ref}: JobPilot is not initialised, give a file path")
    return ref, None


def latest_original(conn: sqlite3.Connection) -> dict | None:
    rows = db.query("SELECT * FROM resumes WHERE kind = 'original' ORDER BY id DESC LIMIT 1", conn=conn)
    return rows[0] if rows else None
