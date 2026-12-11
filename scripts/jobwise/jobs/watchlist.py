"""Company watchlist: public Greenhouse, Lever and Ashby boards checked on demand.

Stored in `<workspace>/watchlist.json` as {"version": 1, "last_run": ISO date or null,
"boards": [{"kind", "board", "filter", "company"}]}. Only public board APIs are
listed here (jobs/feeds.py); LinkedIn and Naukri are never watched.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import paths
from ..output import UsageError, ValidationError
from ..fsutil import write_text_atomic
from . import feeds

FILE_NAME = "watchlist.json"
MAX_BOARDS = 50
MAX_FILTER_CHARS = 200
EMPTY = {"version": 1, "last_run": None, "boards": []}


def watchlist_path() -> Path:
    return paths.workspace_dir() / FILE_NAME


def load() -> dict:
    path = watchlist_path()
    if not path.exists():
        return {**EMPTY, "boards": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("boards"), list):
        raise ValidationError(f"{path} is not a Jobwise watchlist")
    return {"version": 1, "last_run": data.get("last_run"), "boards": [check_entry(b) for b in data["boards"]]}


def save(data: dict) -> None:
    write_text_atomic(watchlist_path(), json.dumps(data, indent=2) + "\n")


def check_entry(entry: dict) -> dict:
    if not isinstance(entry, dict):
        raise ValidationError("watchlist entry must be an object")
    kind, board = entry.get("kind"), entry.get("board")
    if kind not in feeds.FEEDS:
        raise UsageError(f"board kind must be one of {', '.join(feeds.FEEDS)}")
    if not isinstance(board, str) or not feeds.BOARD_RE.match(board):
        raise UsageError(f"invalid board slug: {board!r}")
    keyword = entry.get("filter")
    if keyword is not None and (not isinstance(keyword, str) or len(keyword) > MAX_FILTER_CHARS):
        raise UsageError(f"filter must be text of at most {MAX_FILTER_CHARS} characters")
    company = entry.get("company")
    if company is not None and not isinstance(company, str):
        raise UsageError("company must be text")
    return {"kind": kind, "board": board, "filter": keyword or None, "company": company or None}


def _same(a: dict, kind: str, board: str) -> bool:
    return a["kind"] == kind and a["board"].lower() == board.lower()


def add(entry: dict) -> tuple[dict, bool]:
    """Add or update one board; returns (entry, created)."""
    clean = check_entry(entry)
    data = load()
    others = [b for b in data["boards"] if not _same(b, clean["kind"], clean["board"])]
    created = len(others) == len(data["boards"])
    if created and len(others) >= MAX_BOARDS:
        raise UsageError(f"the watchlist holds at most {MAX_BOARDS} boards")
    save({**data, "boards": [*others, clean]})
    return clean, created


def remove(kind: str, board: str) -> bool:
    data = load()
    kept = [b for b in data["boards"] if not _same(b, kind, board)]
    if len(kept) != len(data["boards"]):
        save({**data, "boards": kept})
    return len(kept) != len(data["boards"])


def mark_run(today: str) -> None:
    save({**load(), "last_run": today})
