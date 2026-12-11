"""Atomic export writes with a fallback for files locked by Excel.

The file is written to a temporary file in the same folder and moved into place
with `os.replace`. When the target is locked (PermissionError, typically because
Excel has it open) the export is saved as `<stem> (updated <YYYYmmdd-HHMM>)<ext>`
next to it and LockedFileError (exit code 5) says where it went.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..output import LockedFileError

TIMESTAMP_FORMAT = "%Y%m%d-%H%M"


def fallback_path(path: Path, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now()).strftime(TIMESTAMP_FORMAT)
    return path.with_name(f"{path.stem} (updated {stamp}){path.suffix}")


def write_atomic(path: Path, write: Callable[[Path], None]) -> Path:
    """Call ``write(tmp)`` then move tmp over ``path``; return ``path``."""
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".~{path.stem}-", suffix=path.suffix, dir=str(path.parent)
    )
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        write(tmp)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def save(path: str | os.PathLike, write: Callable[[Path], None], *, data: dict) -> Path:
    """Write atomically; on a locked target save a fallback copy and raise.

    ``data`` is included in the LockedFileError so the caller's counts survive.
    """
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        return write_atomic(target, write)
    except PermissionError as exc:
        alternative = fallback_path(target)
        try:
            write_atomic(alternative, write)
        except PermissionError as again:
            raise LockedFileError(
                f"{target} is locked or not writable and so is its folder: {again}",
                data={**data, "path": None, "locked": str(target)},
            ) from exc
        raise LockedFileError(
            f"{target.name} is open in another program (close Excel to overwrite it). "
            f"Saved the export to {alternative} instead.",
            data={**data, "path": str(alternative), "locked": str(target)},
        ) from exc
