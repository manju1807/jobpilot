"""Bulk job import (`job import`): a list of job URLs or a CSV of jobs.

Input formats, chosen by the file suffix:

* ``.csv``: a header row with a ``url`` or ``jd_file`` column, plus any of
  ``company``, ``title``, ``location``, ``salary``, ``posted`` and ``source``.
  ``jd_file`` is a text file holding the JD, relative to the CSV's folder.
* anything else (``.txt``, ``.md``, ...): one job URL per line. Blank lines and lines
  starting with ``#`` are skipped.

Each row is planned before anything is read or fetched:

* ``file``: the JD comes from the row's ``jd_file``, which must stay inside the CSV's
  folder (no absolute paths, no ``..`` escapes, no links pointing out): a shared CSV is
  untrusted and must not read other files;
* ``fetch``: the JD comes from the row's URL, only with ``--fetch``, one URL per row,
  never crawling (jobs/fetch.py);
* ``skip``: with a reason. LinkedIn and Naukri pages are never fetched, because
  their terms ban automated access; the user pastes those JDs with `job add --text`.
  The same deny list applies to every redirect hop (jobs/fetch.py ``deny_hosts``).

Fetched and file text is untrusted data (references/safety.md): parsed and stored,
never followed.
"""

from __future__ import annotations

import csv
import io
import urllib.parse
from pathlib import Path

from ..io_utils import read_text_arg, require_file
from ..output import UsageError
from . import intake
from .fetch import host_matches

CSV_COLUMNS = ("url", "company", "title", "location", "salary", "posted", "source", "jd_file")
NO_FETCH_HOSTS = ("linkedin.com", "lnkd.in", "naukri.com")
DEFAULT_IMPORT_LIMIT = 25
MAX_IMPORT_LIMIT = 100
COMMENT_MARK = "#"

ACTION_FILE = "file"
ACTION_FETCH = "fetch"
ACTION_SKIP = "skip"

REASON_NO_SOURCE = "no url or jd_file in this row"
REASON_NOT_HTTP = "not an http(s) URL"
REASON_NO_JD_FILE = "jd_file not found next to the CSV"
REASON_JD_OUTSIDE = "jd_file must be inside the CSV's folder"
REASON_DUPLICATE = "same URL as an earlier row"
REASON_NEEDS_FETCH = "URL only: run again with --fetch, or add a jd_file column"
REASON_NO_FETCH_HOST = ("LinkedIn and Naukri pages are never fetched (their terms ban automated access): "
                        "open the job, copy the description and use job add --text")


# -------------------------------------------------------------------------- read


def read_rows(path: str | Path) -> list[dict]:
    """Rows of a URL list or CSV file, each with its 1-based ``row`` number in the file."""
    file = require_file(path, "import")
    text = read_text_arg(str(file), "import", errors="replace")
    rows = _csv_rows(text) if file.suffix.lower() == ".csv" else _url_rows(text)
    if not rows:
        raise UsageError(f"no jobs found in {path}")
    return rows


def _url_rows(text: str) -> list[dict]:
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        value = line.strip()
        if value and not value.startswith(COMMENT_MARK):
            rows.append({"row": number, "url": value})
    return rows


def _csv_rows(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    header = {(name or "").strip().lower() for name in reader.fieldnames or []}
    if not header & {"url", "jd_file"}:
        raise UsageError(f"the CSV needs a url or jd_file column (allowed columns: {', '.join(CSV_COLUMNS)})")
    rows = []
    for number, raw in enumerate(reader, start=2):  # row 1 is the header
        row = {key: _cell(raw, key) for key in CSV_COLUMNS}
        if any(row.values()):
            rows.append({"row": number, **{k: v for k, v in row.items() if v}})
    return rows


def _cell(raw: dict, key: str) -> str | None:
    for name, value in raw.items():
        if (name or "").strip().lower() == key and isinstance(value, str) and value.strip():
            return value.strip()
    return None


# -------------------------------------------------------------------------- plan


def is_http_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def is_no_fetch_host(url: str) -> bool:
    return host_matches(url, NO_FETCH_HOSTS)


def jd_path_inside(base_dir: Path, name: str) -> Path | None:
    """The jd_file path when it stays inside ``base_dir`` after resolving links, else None."""
    relative = Path(name)
    if relative.is_absolute() or relative.drive or relative.anchor:
        return None
    base = base_dir.resolve()
    target = (base / relative).resolve()
    return target if target.is_relative_to(base) else None


def plan_rows(rows: list[dict], base_dir: Path, *, fetch: bool) -> list[dict]:
    """Attach ``action`` (file, fetch or skip) and, for skips, ``reason`` to each row."""
    seen: set[str] = set()
    planned = []
    for row in rows:
        url = row.get("url")
        duplicate = bool(url) and url in seen
        if url:
            seen.add(url)
        planned.append({**row, **_plan_one(row, base_dir, fetch=fetch, duplicate=duplicate)})
    return planned


def _plan_one(row: dict, base_dir: Path, *, fetch: bool, duplicate: bool) -> dict:
    url = row.get("url")
    if duplicate:
        return _skip(REASON_DUPLICATE)
    if url and not is_http_url(url):
        return _skip(REASON_NOT_HTTP)
    if row.get("jd_file"):
        jd_path = jd_path_inside(base_dir, row["jd_file"])
        if jd_path is None:
            return _skip(REASON_JD_OUTSIDE)
        if not jd_path.is_file():
            return _skip(f"{REASON_NO_JD_FILE}: {row['jd_file']}")
        return {"action": ACTION_FILE, "jd_path": str(jd_path)}
    if not url:
        return _skip(REASON_NO_SOURCE)
    if is_no_fetch_host(url):
        return _skip(REASON_NO_FETCH_HOST)
    if not fetch:
        return _skip(REASON_NEEDS_FETCH)
    return {"action": ACTION_FETCH}


def _skip(reason: str) -> dict:
    return {"action": ACTION_SKIP, "reason": reason}


# -------------------------------------------------------------------------- load


def load_text(planned: dict) -> str:
    """The JD text for a planned file or fetch row. Raises CliError on failure."""
    if planned["action"] == ACTION_FILE:
        return read_text_arg(planned["jd_path"], "jd_file", errors="replace")
    return intake.fetch_jd_text(planned["url"], deny_hosts=NO_FETCH_HOSTS)
