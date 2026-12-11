"""Excel tracker export and import (architecture.md section 11).

Sheet "Tracker" holds the 13 columns from `layout.COLUMNS`, with a Status dropdown,
status colours and a red follow-up date when a follow-up is due. Validation and
formatting cover the data rows plus `SPARE_ROWS` empty rows. Sheet "Summary" uses
COUNTIF formulas over the same range.

Text cells are written as strings, never formulas: text that starts with = + - @ or a
tab/CR gets a leading apostrophe (`layout.escape_cell`), which the import removes.
Only http(s) links become hyperlinks.

openpyxl is optional: callers run `deps.require("openpyxl")` first, and this module
imports it lazily.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .. import deps
from ..io_utils import require_file
from ..output import ValidationError
from . import atomic, layout

SPARE_ROWS = 200
TRACKER_SHEET = "Tracker"
SUMMARY_SHEET = "Summary"
FONT_NAME = "Arial"
FONT_SIZE = 10
HEADER_FILL = "1F4E78"
HEADER_FONT_COLOUR = "FFFFFF"
DATE_FORMAT = "yyyy-mm-dd"
DUE_FILL = "F8CBAD"
DUE_FONT_COLOUR = "9C0006"
HEADER_SCAN_ROWS = 10
MIN_HEADER_MATCHES = 3

# Fill colour per status label (light, readable with black text).
STATUS_FILLS = {
    "To apply": "EDEDED",
    "Applied": "DDEBF7",
    "Viewed": "E4DFEC",
    "Shortlisted": "FFF2CC",
    "Interview": "C6EFCE",
    "Offer": "A9D08E",
    "Rejected": "F4B084",
    "Withdrawn": "D0CECE",
}
COLUMN_WIDTHS = {
    "num": 5, "date_applied": 13, "company": 24, "role": 30, "exp_asked": 10,
    "location": 16, "salary": 16, "apply_via": 14, "status": 13,
    "follow_up_date": 14, "notes": 40, "job_id": 16, "link": 40,
}
DATE_KEYS = ("date_applied", "follow_up_date")
LEGEND = (
    "How to use this tracker",
    "JobPilot regenerates this file on every export: edits made here are overwritten.",
    "Change a status in JobPilot (/jobpilot:track), or edit here and re-import with "
    "'app import --xlsx <file>'.",
    "Pick Status from the dropdown so the colours and the Summary counts stay correct.",
    "A red Follow-up Date means the follow-up is due and the status is still Applied or Viewed.",
    "Response rate = (Shortlisted + Interview + Offer + Rejected) / Applications sent.",
)


def _col(key: str) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(layout.KEYS.index(key) + 1)


def last_row(row_count: int) -> int:
    """Last formatted row: header + data rows + spare rows."""
    return 1 + row_count + SPARE_ROWS


# --------------------------------------------------------------------------- export


def write_tracker(path: str | os.PathLike, rows: list[dict]) -> dict:
    """Write rows to an xlsx tracker; return {"path", "rows"}.

    Raises LockedFileError (exit 5) after saving a fallback copy when the target is
    open in Excel.
    """
    deps.require("openpyxl")
    workbook = build_workbook(rows)
    saved = atomic.save(path, lambda tmp: workbook.save(str(tmp)), data={"rows": len(rows)})
    return {"path": str(saved), "rows": len(rows)}


def build_workbook(rows: list[dict]):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = TRACKER_SHEET
    end = last_row(len(rows))
    _write_header(sheet)
    _write_rows(sheet, rows, end)
    _add_status_rules(sheet, end)
    _add_follow_up_rule(sheet, end)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{_col(layout.KEYS[-1])}{end}"
    _build_summary(workbook.create_sheet(SUMMARY_SHEET), end)
    return workbook


def _write_header(sheet) -> None:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    thin = Side(style="thin", color="A6A6A6")
    for index, header in enumerate(layout.HEADERS, start=1):
        cell = sheet.cell(row=1, column=index, value=header)
        cell.font = Font(name=FONT_NAME, size=FONT_SIZE, bold=True, color=HEADER_FONT_COLOUR)
        cell.fill = PatternFill("solid", start_color=HEADER_FILL, end_color=HEADER_FILL)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    sheet.row_dimensions[1].height = 30
    for key, width in COLUMN_WIDTHS.items():
        sheet.column_dimensions[_col(key)].width = width


def _write_rows(sheet, rows: list[dict], end: int) -> None:
    from openpyxl.styles import Alignment, Font

    font = Font(name=FONT_NAME, size=FONT_SIZE)
    link_font = Font(name=FONT_NAME, size=FONT_SIZE, color="0563C1", underline="single")
    wrap = Alignment(vertical="top", wrap_text=True)
    for row_index in range(2, end + 1):
        row = rows[row_index - 2] if row_index - 2 < len(rows) else {}
        for col_index, key in enumerate(layout.KEYS, start=1):
            value = _cell_value(key, row)
            cell = sheet.cell(row=row_index, column=col_index, value=value)
            if isinstance(value, str):
                cell.data_type = "s"  # never a formula, whatever the text starts with
            cell.font = font
            if key in DATE_KEYS:
                cell.number_format = DATE_FORMAT
            elif key == "notes":
                cell.alignment = wrap
            elif key == "link" and layout.safe_link(row.get("link")):
                cell.hyperlink = layout.safe_link(row["link"])
                cell.font = link_font


def _cell_value(key: str, row: dict) -> Any:
    value = row.get(key)
    if value in (None, ""):
        return None
    if key in DATE_KEYS:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return layout.escape_cell(str(value))  # keep a non-ISO value visible, never a formula
    return layout.escape_cell(value)


def _add_status_rules(sheet, end: int) -> None:
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    column = _col("status")
    target = f"{column}2:{column}{end}"
    labels = ",".join(layout.STATUS_LABELS.values())
    validation = DataValidation(
        type="list",
        formula1=f'"{labels}"',
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Status",
        error="Pick a status from the list.",
    )
    validation.add(target)
    sheet.add_data_validation(validation)
    for label, colour in STATUS_FILLS.items():
        fill = PatternFill("solid", start_color=colour, end_color=colour, bgColor=colour)
        rule = CellIsRule(operator="equal", formula=[f'"{label}"'], fill=fill)
        sheet.conditional_formatting.add(target, rule)


def _add_follow_up_rule(sheet, end: int) -> None:
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Font, PatternFill

    follow, status = _col("follow_up_date"), _col("status")
    formula = (
        f'AND(${follow}2<>"",${follow}2<=TODAY(),'
        f'OR(${status}2="Applied",${status}2="Viewed"))'
    )
    rule = FormulaRule(
        formula=[formula],
        fill=PatternFill("solid", start_color=DUE_FILL, end_color=DUE_FILL, bgColor=DUE_FILL),
        font=Font(color=DUE_FONT_COLOUR, bold=True),
        stopIfTrue=False,
    )
    sheet.conditional_formatting.add(f"{follow}2:{follow}{end}", rule)


# --------------------------------------------------------------------------- summary


def summary_formulas(end: int) -> list[tuple[str, str]]:
    """(label, formula) pairs for the Summary sheet, in order."""
    status_col, follow_col = _col("status"), _col("follow_up_date")
    status_range = f"{TRACKER_SHEET}!${status_col}$2:${status_col}${end}"
    follow_range = f"{TRACKER_SHEET}!${follow_col}$2:${follow_col}${end}"
    pairs = [
        (label, f'=COUNTIF({status_range},"{label}")')
        for label in layout.STATUS_LABELS.values()
    ]
    first, last_status = 3, 2 + len(pairs)
    total_row = last_status + 2  # one blank row after the status counts
    sent_row = total_row + 1
    responses = "+".join(
        f"B{first + list(layout.STATUS_LABELS).index(status)}"
        for status in layout.RESPONSE_STATUSES
    )
    due = "+".join(
        f'COUNTIFS({follow_range},"<="&TODAY(),{status_range},"{label}")'
        for label in ("Applied", "Viewed")
    )
    pairs += [
        ("Total tracked", f"=COUNTA({status_range})"),
        ("Applications sent", f'=B{total_row}-COUNTIF({status_range},"To apply")'),
        ("Response rate", f"=IFERROR(({responses})/B{sent_row},0)"),
        ("Follow-ups due", f"={due}"),
    ]
    return pairs


def _build_summary(sheet, end: int) -> None:
    from openpyxl.styles import Font, PatternFill

    plain = Font(name=FONT_NAME, size=FONT_SIZE)
    bold = Font(name=FONT_NAME, size=FONT_SIZE, bold=True)
    header_font = Font(name=FONT_NAME, size=FONT_SIZE, bold=True, color=HEADER_FONT_COLOUR)
    fill = PatternFill("solid", start_color=HEADER_FILL, end_color=HEADER_FILL)
    title = sheet["A1"]
    title.value = "JobPilot tracker summary"
    title.font = Font(name=FONT_NAME, size=12, bold=True)
    for column, text in (("A", "Status"), ("B", "Count")):
        cell = sheet[f"{column}2"]
        cell.value, cell.font, cell.fill = text, header_font, fill
    row = 3
    status_count = len(layout.STATUS_LABELS)
    for index, (label, formula) in enumerate(summary_formulas(end)):
        if index == status_count:
            row += 1  # blank line between the status counts and the totals
        font = bold if index >= status_count else plain
        sheet.cell(row=row, column=1, value=label).font = font
        cell = sheet.cell(row=row, column=2, value=formula)
        cell.font = font
        if label == "Response rate":
            cell.number_format = "0.0%"
        row += 1
    row += 1
    for index, line in enumerate(LEGEND):
        sheet.cell(row=row + index, column=1, value=line).font = bold if index == 0 else plain
    sheet.column_dimensions["A"].width = 22
    sheet.column_dimensions["B"].width = 12


# --------------------------------------------------------------------------- import


def read_tracker(path: str | os.PathLike) -> list[dict]:
    """Read tracker rows from an xlsx file (sheet "Tracker", else the first sheet).

    The header row is found in the first rows of the sheet, so a title row above
    it is fine. Rows come back keyed by `layout.KEYS`, with `_row` set to the sheet
    row number; empty rows are dropped.
    """
    deps.require("openpyxl")
    from openpyxl import load_workbook

    source = require_file(path, "tracker")
    # Not read_only: hyperlink targets are only available in the normal mode.
    workbook = load_workbook(str(source), data_only=True)
    try:
        sheet = workbook[TRACKER_SHEET] if TRACKER_SHEET in workbook.sheetnames else workbook.worksheets[0]
        values = [[_link_or_value(cell) for cell in row] for row in sheet.iter_rows()]
    finally:
        workbook.close()
    return rows_from_table(values)


def _link_or_value(cell: Any) -> Any:
    """A cell's value; a cell showing text such as "Open job" over an http(s) hyperlink
    becomes a `LinkedText` that remembers both, so only the link column uses the target."""
    link = getattr(getattr(cell, "hyperlink", None), "target", None)
    if link and layout.safe_link(link) and not layout.safe_link(cell.value):
        return LinkedText(cell.value, link)
    return cell.value


@dataclass(frozen=True)
class LinkedText:
    shown: Any
    target: str


def rows_from_table(values: list[list[Any]]) -> list[dict]:
    """Turn a list of sheet rows (header somewhere near the top) into row dicts."""
    header_index, mapping = _find_header(values)
    rows = []
    for offset, raw in enumerate(values[header_index + 1:], start=header_index + 2):
        row = {key: _column_value(key, raw[col]) if col < len(raw) else None for col, key in mapping.items()}
        if any(value not in (None, "") for key, value in row.items() if key != "num"):
            rows.append({**row, "_row": offset})
    return rows


def _find_header(values: list[list[Any]]) -> tuple[int, dict[int, str]]:
    for index, raw in enumerate(values[:HEADER_SCAN_ROWS]):
        mapping: dict[int, str] = {}
        for col, cell in enumerate(raw):
            key = layout.header_key(cell)
            if key and key not in mapping.values():
                mapping[col] = key
        if len(mapping) >= MIN_HEADER_MATCHES and (
            "company" in mapping.values() or "link" in mapping.values()
        ):
            return index, mapping
    raise ValidationError(
        "no tracker header row found: expected columns such as "
        + ", ".join(layout.HEADERS)
    )


def _column_value(key: str, value: Any) -> Any:
    """Hyperlink targets feed only the link column; elsewhere the shown text is kept."""
    if isinstance(value, LinkedText):
        return value.target if key == "link" else _plain(value.shown)
    return _plain(value)


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return layout.unescape_cell(value)
