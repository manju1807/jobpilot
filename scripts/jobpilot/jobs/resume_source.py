"""Read the text of the user's latest original resume for job-fit scoring.

The resume row comes from the ``resumes`` table (written by `resume add`, package A).
Text formats: .md, .markdown and .txt are read directly; .pdf needs pdfminer.six and
.docx needs python-docx, both loaded through `deps.require` (re-run under uv when
missing). Relative paths are resolved against the workspace.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .. import db, deps, paths
from ..output import ValidationError

TEXT_SUFFIXES = (".md", ".markdown", ".txt")


def latest_original(conn: sqlite3.Connection) -> dict | None:
    rows = db.query(
        "SELECT * FROM resumes WHERE kind = 'original' ORDER BY created_at DESC, id DESC LIMIT 1",
        conn=conn,
    )
    return rows[0] if rows else None


def resolve(path_text: str) -> Path:
    path = Path(path_text).expanduser()
    return path if path.is_absolute() else paths.workspace_dir() / path


def require_reader(path: Path) -> None:
    """Load the optional dependency a resume format needs (call before any write)."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        deps.require("pdfminer", "pdfminer.six")
    elif suffix == ".docx":
        deps.require("docx", "python-docx")


def read_text(path: Path) -> str:
    """Extract plain text from a resume file."""
    if not path.is_file():
        raise ValidationError(f"resume file not found: {path}")
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        high_level = deps.require("pdfminer.high_level", "pdfminer.six")
        return high_level.extract_text(str(path)) or ""
    if suffix == ".docx":
        docx = deps.require("docx", "python-docx")
        return "\n".join(paragraph.text for paragraph in docx.Document(str(path)).paragraphs)
    raise ValidationError(f"unsupported resume format {suffix or '(none)'}: use .md, .txt, .pdf or .docx")


def load_latest(conn: sqlite3.Connection) -> tuple[dict | None, str | None]:
    """(resume row, text) for the latest original resume, or (None, None) when there is none."""
    row = latest_original(conn)
    if row is None:
        return None, None
    path = resolve(row["path"])
    require_reader(path)
    return row, read_text(path)
