"""SessionStart hook: one line on what is due, so the user knows where they stand.

Prints nothing when the workspace is not set up, when nothing is due, or when the
user turned it off (`config set session_note false`). Reads the database only; never
writes, never fails the session (errors go to stderr, exit code is always 0).
Run by hooks/run-python.mjs ("session" mode).
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from jobwise import db, paths  # noqa: E402
from jobwise.jobs import watchlist  # noqa: E402
from jobwise.tracker import dates, layout  # noqa: E402

INTERVIEW_WINDOW_DAYS = 3
READ_TIMEOUT_SECONDS = 1
OPEN_STATUSES = ("new", "shortlisted")


def _count(conn, sql: str, params: tuple = ()) -> int:
    return int(db.query(sql, params, conn=conn)[0]["n"])


def counts(conn) -> dict[str, int]:
    today = dates.today()
    marks = ",".join("?" * len(layout.FOLLOW_UP_STATUSES))
    soon = (today + timedelta(days=INTERVIEW_WINDOW_DAYS + 1)).isoformat()
    open_marks = ",".join("?" * len(OPEN_STATUSES))
    return {
        "follow_ups": _count(conn, "SELECT COUNT(*) AS n FROM applications WHERE follow_up_date IS NOT NULL "
                                   f"AND follow_up_date <= ? AND status IN ({marks})",
                             (today.isoformat(), *layout.FOLLOW_UP_STATUSES)),
        "interviews": _count(conn, "SELECT COUNT(*) AS n FROM interviews WHERE scheduled_at >= ? AND scheduled_at < ?",
                             (db.utc_now(), soon)),
        "unchecked": _count(conn, f"SELECT COUNT(*) AS n FROM jobs j WHERE j.status IN ({open_marks}) AND NOT EXISTS "
                                  "(SELECT 1 FROM assessments a WHERE a.job_id = j.id AND a.fit_band IS NOT NULL)",
                            OPEN_STATUSES),
        "watch_due": int(_watch_due(today.isoformat())),
    }


def _watch_due(today: str) -> bool:
    data = watchlist.load()
    return bool(data["boards"]) and data["last_run"] != today


def note(found: dict[str, int]) -> str:
    parts = []
    if found["interviews"]:
        parts.append(f"{found['interviews']} interview(s) in the next {INTERVIEW_WINDOW_DAYS} days")
    if found["follow_ups"]:
        parts.append(f"{found['follow_ups']} follow-up(s) due")
    if found["unchecked"]:
        parts.append(f"{found['unchecked']} saved job(s) not scored yet")
    if found.get("watch_due"):
        parts.append("watched boards not checked today")
    if not parts:
        return ""
    return "Jobwise: " + ", ".join(parts) + ". Type /jobwise:next for the next step."


def main() -> int:
    try:
        if not paths.db_path().exists() or not paths.load_config().get("session_note", True):
            return 0
        conn = sqlite3.connect(f"{paths.db_path().resolve().as_uri()}?mode=ro", uri=True, timeout=READ_TIMEOUT_SECONDS)
        conn.row_factory = sqlite3.Row
        try:
            text = note(counts(conn))
        finally:
            conn.close()
        if text:
            sys.stdout.write(text + "\n")
    except Exception as exc:  # noqa: BLE001 - a status note must never break the session
        sys.stderr.write(f"Jobwise session note skipped: {type(exc).__name__}: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
