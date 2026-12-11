"""Read the text of the user's latest original resume for job-fit scoring.

The resume row comes from `profile.resumes.latest_original` (written by `resume add`
and `profile import-resume`), and the text from `profile.text.read_document`, the
same reader the resume scorer uses: .md/.txt directly, .pdf through pdfminer.six and
.docx through python-docx (loaded with `deps.require`, re-run under uv when missing).
Relative paths are resolved against the workspace.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .. import paths
from ..output import ValidationError
from ..profile import resumes
from ..profile import text as doc_text


def resolve(path_text: str) -> Path:
    path = Path(path_text).expanduser()
    return path if path.is_absolute() else paths.workspace_dir() / path


def load_latest(conn: sqlite3.Connection) -> tuple[dict | None, str | None]:
    """(resume row, text) for the latest original resume, or (None, None) when there is none."""
    row = resumes.latest_original(conn)
    if row is None:
        return None, None
    path = resolve(row["path"])
    if not path.is_file():
        raise ValidationError(f"registered resume file is missing: {path}; run 'resume add' again")
    doc_text.require_reader(path)
    return row, doc_text.read_document(path).text
