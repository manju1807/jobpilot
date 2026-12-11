"""Reading user-supplied text arguments: a file path, or '-' for stdin.

Every command that takes text through a FILE|- argument (job add --text, job note,
contact log-outreach, interview note --questions, resume score --judgments) uses
`read_text_arg`, and every other file argument (resumes, extension backups, tracker
imports) goes through `require_file`. A missing file is always a usage error (exit 1,
architecture.md section 10); undecodable bytes are a validation error (exit 2).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .output import UsageError, ValidationError

STDIN_MARK = "-"


def read_stdin() -> str:
    """All of stdin as text (the CLI reconfigures stdin to UTF-8 at start-up)."""
    return sys.stdin.read()


def require_file(spec: str | Path, label: str = "") -> Path:
    """The path of an existing file the user named; a missing file is a usage error (exit 1)."""
    path = Path(spec).expanduser()
    if not path.is_file():
        raise UsageError(f"{label + ' ' if label else ''}file not found: {spec}")
    return path


def read_text_arg(spec: str, label: str, *, errors: str = "strict") -> str:
    """Return the text of ``spec``: stdin for '-', otherwise a UTF-8 file.

    A missing file raises UsageError (exit 1). With ``errors="strict"`` a file that
    is not UTF-8 raises ValidationError (exit 2); pass ``errors="replace"`` for
    pasted text where a stray byte should not stop the command.
    """
    if spec == STDIN_MARK:
        return read_stdin()
    path = require_file(spec, label)
    try:
        return path.read_text(encoding="utf-8-sig", errors=errors)
    except UnicodeDecodeError as exc:
        raise ValidationError(f"{label} file is not UTF-8 text: {spec}") from exc
