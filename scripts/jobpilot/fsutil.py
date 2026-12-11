"""Atomic file writes shared by every module that saves a file.

`write_atomic(path, write)` calls ``write(tmp)`` on a temporary file in the target's
folder and moves it into place with `os.replace`, so readers never see a half-written
file. On Windows `os.replace` fails with PermissionError while another process holds
the target open for a moment (an antivirus scan, a second JobPilot run); the move is
retried a few times before the error is raised to the caller.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

REPLACE_ATTEMPTS = 4
REPLACE_DELAY_SECONDS = 0.05


def _replace_with_retry(source: Path, target: Path) -> None:
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_DELAY_SECONDS * (attempt + 1))


def write_atomic(path: str | os.PathLike, write: Callable[[Path], None]) -> Path:
    """Call ``write(tmp)`` then move tmp over ``path``; return ``path``.

    The parent folder is created when missing. The temporary file is removed when
    ``write`` or the move fails.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".~{target.stem}-", suffix=target.suffix, dir=str(target.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        write(tmp)
        _replace_with_retry(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return target


def write_text_atomic(path: str | os.PathLike, text: str, *, encoding: str = "utf-8",
                      newline: str | None = None) -> Path:
    """Write ``text`` atomically."""

    def _write(tmp: Path) -> None:
        with tmp.open("w", encoding=encoding, newline=newline) as handle:
            handle.write(text)

    return write_atomic(path, _write)


def write_json_atomic(path: str | os.PathLike, value: Any, *, sort_keys: bool = False) -> Path:
    """Write ``value`` as indented UTF-8 JSON with a trailing newline, atomically."""
    text = json.dumps(value, indent=2, ensure_ascii=False, sort_keys=sort_keys) + "\n"
    return write_text_atomic(path, text)
