"""CSV tracker export and import: the xlsx columns, UTF-8 with a BOM for Excel.

Text that a spreadsheet would run as a formula gets a leading apostrophe on export
(`layout.escape_cell`); the import (`xlsx.rows_from_table`) removes it again.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

from ..output import ValidationError
from . import atomic, layout
from .xlsx import rows_from_table

ENCODING = "utf-8-sig"


def write_tracker(path: str | os.PathLike, rows: list[dict]) -> dict:
    """Write rows as CSV atomically; return {"path", "rows"}.

    Raises LockedFileError (exit 5) after saving a fallback copy when the target is
    locked.
    """

    def _write(tmp: Path) -> None:
        with tmp.open("w", encoding=ENCODING, newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(layout.HEADERS)
            for row in rows:
                writer.writerow(["" if row.get(key) is None else layout.escape_cell(row[key])
                                 for key in layout.KEYS])

    saved = atomic.save(path, _write, data={"rows": len(rows)})
    return {"path": str(saved), "rows": len(rows)}


def read_tracker(path: str | os.PathLike) -> list[dict]:
    """Read tracker rows from a CSV file with the same headers (aliases accepted)."""
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValidationError(f"no such file: {source}")
    try:
        with source.open("r", encoding=ENCODING, newline="") as handle:
            values = [list(row) for row in csv.reader(handle)]
    except UnicodeDecodeError as exc:
        raise ValidationError(f"{source} is not UTF-8 text: save it as 'CSV UTF-8'") from exc
    return rows_from_table(values)
