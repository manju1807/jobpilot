"""Output helpers: the --json envelope, human rendering, errors and exit codes.

Every command handler returns either plain data (anything JSON-serialisable) or a
`Result`. The CLI turns that into one of:

* `--json`: ``{"ok": bool, "data": ..., "error": str | null}`` on stdout;
* human mode: readable text on stdout, errors on stderr.

Handlers signal failure by raising a `CliError` subclass; its ``exit_code`` follows
architecture.md section 10.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any, TextIO

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_VALIDATION = 2
EXIT_MISSING_DEPENDENCY = 3
EXIT_NOT_INITIALISED = 4
EXIT_LOCKED = 5


class CliError(Exception):
    """An error with a user-facing message and a documented exit code."""

    exit_code = EXIT_USAGE

    def __init__(self, message: str, *, data: Any = None, exit_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.data = data
        if exit_code is not None:
            self.exit_code = exit_code


class UsageError(CliError):
    exit_code = EXIT_USAGE


class ValidationError(CliError):
    exit_code = EXIT_VALIDATION


class MissingDependencyError(CliError):
    exit_code = EXIT_MISSING_DEPENDENCY


class NotInitialisedError(CliError):
    exit_code = EXIT_NOT_INITIALISED


class LockedFileError(CliError):
    exit_code = EXIT_LOCKED


@dataclass(frozen=True)
class Result:
    """A handler result with optional custom human text, error and exit code."""

    data: Any = None
    text: str | None = None
    error: str | None = None
    exit_code: int = EXIT_OK


def envelope(ok: bool, data: Any = None, error: str | None = None) -> dict:
    """Build the machine-output envelope from architecture.md section 11."""
    return {"ok": bool(ok), "data": data, "error": error}


def to_json(value: Any, *, indent: int | None = 2) -> str:
    """Serialise to ASCII-safe JSON (safe on any console code page)."""
    return json.dumps(value, indent=indent, ensure_ascii=True, default=str, sort_keys=False)


def render_human(data: Any, indent: int = 0) -> str:
    """Render data as readable `key: value` text."""
    pad = "  " * indent
    if isinstance(data, dict):
        if not data:
            return pad + "(empty)"
        lines = []
        for key, value in data.items():
            if isinstance(value, (dict, list)) and value:
                lines.append(f"{pad}{key}:")
                lines.append(render_human(value, indent + 1))
            else:
                lines.append(f"{pad}{key}: {_scalar(value)}")
        return "\n".join(lines)
    if isinstance(data, list):
        if not data:
            return pad + "(none)"
        lines = []
        for item in data:
            if isinstance(item, (dict, list)):
                lines.append(f"{pad}-")
                lines.append(render_human(item, indent + 1))
            else:
                lines.append(f"{pad}- {_scalar(item)}")
        return "\n".join(lines)
    return pad + _scalar(data)


def _scalar(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (dict, list)):
        return to_json(value, indent=None)
    return str(value)


def emit(result: Any, *, as_json: bool, stream: TextIO | None = None) -> int:
    """Print a handler result and return its exit code."""
    if not isinstance(result, Result):
        result = Result(data=result)
    out = stream or sys.stdout
    ok = result.error is None and result.exit_code == EXIT_OK
    if as_json:
        out.write(to_json(envelope(ok, result.data, result.error)) + "\n")
        return result.exit_code
    text = result.text if result.text is not None else render_human(result.data)
    if text:
        out.write(text + "\n")
    if result.error:
        sys.stderr.write(f"error: {result.error}\n")
    return result.exit_code


def emit_error(error: CliError, *, as_json: bool) -> int:
    """Print a CliError in the right format and return its exit code."""
    if as_json:
        sys.stdout.write(to_json(envelope(False, error.data, error.message)) + "\n")
    else:
        if error.data is not None:
            sys.stdout.write(render_human(error.data) + "\n")
        sys.stderr.write(f"error: {error.message}\n")
    return error.exit_code


def say(args: Any, text: str) -> None:
    """Print progress text in human mode only (keeps --json stdout clean)."""
    if not getattr(args, "json", False):
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
