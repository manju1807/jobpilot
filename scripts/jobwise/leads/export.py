"""CSV and xlsx dumps of company hiring contacts (the daily "new records" file).

Cells come from web pages, so text a spreadsheet would run as a formula gets a leading
apostrophe (`tracker.layout.escape_cell`). openpyxl is optional: callers run
`deps.require("openpyxl")` before an xlsx export.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .. import paths
from ..tracker import atomic, dates
from ..tracker.layout import escape_cell

COLUMNS = (
    ("contact_id", "id"), ("company", "company"), ("domain", "domain"), ("email", "email"),
    ("source_url", "source_url"), ("website", "website"), ("careers_url", "careers_url"),
    ("industry", "industry"), ("size", "size"), ("headquarters", "headquarters"),
    ("hiring_roles", "hiring_roles"), ("notes", "notes"), ("status", "status"),
    ("run_id", "run_id"), ("added_on", "created_at"),
)
HEADERS = tuple(header for header, _ in COLUMNS)
CSV_ENCODING = "utf-8-sig"
SHEET_TITLE = "Leads"


def default_path(kind: str, *, run_id: int | None, since: str | None) -> Path:
    stem = f"leads-since-{since}" if since else f"leads-run-{run_id}"
    return paths.workspace_dir() / "exports" / f"{stem}.{kind}"


def _cells(row: dict) -> list:
    values = []
    for _, key in COLUMNS:
        value = row.get(key)
        if key == "created_at":
            value = dates.local_date(value)
        values.append("" if value is None else escape_cell(value))
    return values


def write_csv(path: Path, rows: list[dict]) -> Path:
    def _write(tmp: Path) -> None:
        with tmp.open("w", encoding=CSV_ENCODING, newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(HEADERS)
            writer.writerows(_cells(row) for row in rows)

    return atomic.save(path, _write, data={"rows": len(rows)})


def write_xlsx(path: Path, rows: list[dict]) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    def _write(tmp: Path) -> None:
        book = Workbook()
        sheet = book.active
        sheet.title = SHEET_TITLE
        sheet.append(list(HEADERS))
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            sheet.append(_cells(row))
        sheet.freeze_panes = "A2"
        book.save(tmp)

    return atomic.save(path, _write, data={"rows": len(rows)})
