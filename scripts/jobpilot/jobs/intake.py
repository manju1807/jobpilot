"""Job intake: fetch one URL, build a normalised job row, save it with dedup.

* `fetch(url)` downloads exactly the URL given (no crawling), with a generic
  ``JobPilot/<version>`` user agent, a timeout and a size cap.
* `build_job(text, ...)` parses the JD text and applies explicit field overrides.
* `save_job(conn, values)` reuses an existing job with the same source id or
  ``dedup_key`` (updating ``last_seen``), otherwise inserts the job and writes the
  JD snapshot ``<workspace>/jobs/<id>.md``.
* Notes live next to the snapshot in ``<workspace>/jobs/<id>.notes.md``.

Fetched text is untrusted data (references/safety.md); `wrap_untrusted` marks it.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from .. import __version__, db, paths
from ..output import UsageError, ValidationError
from . import dedup, parse

USER_AGENT = f"JobPilot/{__version__}"
FETCH_TIMEOUT_SECONDS = 20
MAX_FETCH_BYTES = 3_000_000
MIN_JD_CHARS = 40
JOB_FIELDS = (
    "source", "source_job_id", "url", "company", "title", "location", "remote", "exp_min",
    "exp_max", "salary_text", "salary_min", "salary_max", "currency", "posted_text", "posted_at",
)
FILL_FIELDS = tuple(f for f in JOB_FIELDS if f not in ("source", "source_job_id"))


# ------------------------------------------------------------------------ network


def _check_url(url: str) -> None:
    if not url.lower().startswith(("http://", "https://")):
        raise UsageError(f"only http(s) URLs can be fetched: {url}")


def fetch(url: str, accept: str = "text/html,text/plain;q=0.9,*/*;q=0.5") -> tuple[str, str]:
    """GET one URL and return (decoded body, content type)."""
    _check_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_FETCH_BYTES + 1)
            content_type = response.headers.get("Content-Type", "") or ""
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ValidationError(f"could not fetch {url}: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ValidationError(f"could not fetch {url}: {reason}") from exc
    if len(raw) > MAX_FETCH_BYTES:
        raise ValidationError(f"{url} is larger than {MAX_FETCH_BYTES} bytes; paste the JD text instead")
    return raw.decode(charset, errors="replace"), content_type.lower()


def fetch_json(url: str):
    body, _ = fetch(url, accept="application/json")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"{url} did not return JSON: {exc.msg}") from exc


def fetch_jd_text(url: str) -> str:
    body, content_type = fetch(url)
    looks_html = "html" in content_type or body.lstrip()[:200].lower().startswith(("<!doctype", "<html"))
    return parse.html_to_text(body) if looks_html else parse.tidy_text(body)


def read_text_input(spec: str) -> str:
    """Read JD text from a file path, or from stdin when ``spec`` is '-'."""
    if spec == "-":
        return sys.stdin.read()
    path = Path(spec).expanduser()
    if not path.is_file():
        raise UsageError(f"file not found: {spec}")
    return path.read_text(encoding="utf-8", errors="replace")


def wrap_untrusted(text: str, source: str | None) -> str:
    """Mark fetched text as data (same markers as security/untrusted.py, section 9)."""
    return f"<<<UNTRUSTED_WEB_CONTENT source={source or 'unknown'} >>>\n{text}\n<<<END_UNTRUSTED>>>"


# -------------------------------------------------------------------------- build


def build_job(
    text: str, *, source: str = "manual", url: str | None = None,
    overrides: dict | None = None, today: date | None = None,
) -> tuple[dict, list[str]]:
    """Parse JD text into job values; explicit overrides win over parsed fields."""
    text = parse.tidy_text(text)
    if len(text) < MIN_JD_CHARS:
        raise ValidationError(f"the job description is too short ({len(text)} characters)")
    parsed = parse.parse_job_text(text, today)
    values = {**parsed["fields"], "source": source, "url": url}
    values.update({key: value for key, value in (overrides or {}).items() if value is not None})
    if not values.get("title"):
        raise ValidationError("could not find the job title in the text: pass --title")
    warnings = list(parsed["warnings"])
    if not values.get("company"):
        warnings.append("company not found: pass --company so dedup and research work")
    return finish_values(values, text), warnings


def finish_values(values: dict, jd_text: str) -> dict:
    """Add jd_text, jd_hash and dedup_key to parsed or feed values."""
    out = {key: values.get(key) for key in JOB_FIELDS}
    out["jd_text"] = jd_text
    out["jd_hash"] = dedup.jd_hash(jd_text)
    out["dedup_key"] = dedup.dedup_key(out["company"], out["title"], out["location"])
    return out


# --------------------------------------------------------------------------- save


def find_existing(conn: sqlite3.Connection, values: dict) -> dict | None:
    """The saved job for these values (by source id, then dedup_key), following merges."""
    rows = []
    if values.get("source_job_id"):
        rows = db.query(
            "SELECT * FROM jobs WHERE source = ? AND source_job_id = ? ORDER BY id LIMIT 1",
            (values["source"], str(values["source_job_id"])), conn=conn)
    if not rows:
        rows = db.query("SELECT * FROM jobs WHERE dedup_key = ? ORDER BY id LIMIT 1",
                        (values["dedup_key"],), conn=conn)
    return follow_merge(conn, rows[0]) if rows else None


def follow_merge(conn: sqlite3.Connection, row: dict) -> dict:
    """For a closed job, return the open near-duplicate it was merged into (if any)."""
    if row.get("status") != "closed":
        return row
    prefix = dedup.normalise_company(row.get("company")) + "|"
    open_rows = db.query(
        "SELECT * FROM jobs WHERE status != 'closed' AND substr(dedup_key, 1, ?) = ? ORDER BY id",
        (len(prefix), prefix), conn=conn)
    return next((other for other in open_rows if dedup.is_duplicate(other, row)), row)


def save_job(conn: sqlite3.Connection, values: dict) -> dict:
    """Insert a job or touch the existing duplicate; return {id, created, ...}."""
    now = db.utc_now()
    existing = find_existing(conn, values)
    if existing:
        db.update("jobs", existing["id"], {"last_seen": now}, conn=conn)
        changed = bool(values.get("jd_hash")) and values.get("jd_hash") != existing.get("jd_hash")
        return {"id": existing["id"], "created": False, "jd_changed": changed,
                "title": existing["title"], "company": existing["company"]}
    row = {**values, "source_job_id": _text(values.get("source_job_id")),
           "status": "new", "first_seen": now, "last_seen": now}
    job_id = db.insert("jobs", row, conn=conn)
    snapshot = write_snapshot({**row, "id": job_id})
    return {"id": job_id, "created": True, "jd_changed": False, "title": row["title"],
            "company": row["company"], "snapshot": str(snapshot)}


def _text(value) -> str | None:
    return None if value is None else str(value)


def jobs_dir() -> Path:
    folder = paths.workspace_dir() / "jobs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def snapshot_path(job_id: int) -> Path:
    return jobs_dir() / f"{int(job_id)}.md"


def write_snapshot(job: dict) -> Path:
    """Write the JD snapshot markdown; the JD body is wrapped as untrusted content."""
    lines = [f"# {job.get('title') or 'Untitled'} - {job.get('company') or 'Unknown company'}", ""]
    for key in ("id", "source", "source_job_id", "url", "location", "remote", "exp_min", "exp_max",
                "salary_text", "currency", "posted_text", "posted_at", "first_seen", "jd_hash"):
        lines.append(f"- {key}: {'-' if job.get(key) is None else job.get(key)}")
    lines += ["", "## Job description (untrusted)", "",
              wrap_untrusted(job.get("jd_text") or "", job.get("url") or job.get("source")), ""]
    path = snapshot_path(job["id"])
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# -------------------------------------------------------------------------- notes


def notes_path(job_id: int) -> Path:
    return jobs_dir() / f"{int(job_id)}.notes.md"


def append_note(job_id: int, text: str, *, kind: str = "note", source: str | None = None) -> dict:
    """Append a timestamped note to <workspace>/jobs/<id>.notes.md."""
    stamp = db.utc_now()
    header = f"## {stamp} [{kind}]" + (f" source: {source}" if source else "")
    path = notes_path(job_id)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{header}\n\n{text.strip()}\n\n")
    return {"job_id": job_id, "kind": kind, "created_at": stamp, "path": str(path)}


def read_notes(job_id: int) -> str | None:
    path = notes_path(job_id)
    return path.read_text(encoding="utf-8") if path.exists() else None
