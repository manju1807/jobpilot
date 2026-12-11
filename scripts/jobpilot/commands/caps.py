"""`caps check <board>` and `caps use <board>`: daily application caps (package C).

Counters live in ``<state>/daily-caps.json`` keyed by the local date::

    {"2026-12-11": {"naukri": 3, "ats": 1}}

Limits come from config ``daily_caps``. ATS names (greenhouse, lever, ashby, workday,
company_site) share the ``ats`` cap. ``check`` exits 2 when the cap is reached; ``use``
refuses (exit 2) to count past the cap.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import date
from pathlib import Path

from .. import audit, paths
from ..cli import group_parser
from ..output import EXIT_VALIDATION, Result, ValidationError

CAPS_FILENAME = "daily-caps.json"
KEEP_DAYS = 14
BOARD_ALIASES = {
    "greenhouse": "ats",
    "lever": "ats",
    "ashby": "ats",
    "workday": "ats",
    "company_site": "ats",
    "company-site": "ats",
}


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "caps", "daily application caps per board")
    check = verbs.add_parser("check", help="show today's count; exit 2 when the cap is reached")
    check.add_argument("board", help="naukri, linkedin, ats (or greenhouse, lever, ashby, workday)")
    check.set_defaults(func=cmd_check)
    use = verbs.add_parser("use", help="count one submitted application for today")
    use.add_argument("board")
    use.set_defaults(func=cmd_use)


def caps_path() -> Path:
    return paths.state_dir() / CAPS_FILENAME


def today() -> str:
    """The local date as YYYY-MM-DD (caps reset at local midnight)."""
    return date.today().isoformat()


def resolve_board(name: str, caps: dict) -> str:
    board = name.strip().lower()
    board = BOARD_ALIASES.get(board, board)
    if board not in caps:
        known = ", ".join(sorted({*caps, *BOARD_ALIASES}))
        raise ValidationError(f"no daily cap configured for board {name!r}; known boards: {known}")
    return board


def read_counts() -> dict:
    path = caps_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read {path}: {exc}; delete it to reset the counters") from exc
    if not isinstance(data, dict):
        raise ValidationError(f"{path} must contain a JSON object; delete it to reset the counters")
    return data


def write_counts(counts: dict) -> None:
    """Atomically write the counters, keeping only the most recent days."""
    recent = dict(sorted(counts.items())[-KEEP_DAYS:])
    path = caps_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".caps-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(recent, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def status(board_name: str) -> dict:
    caps = paths.load_config().get("daily_caps") or {}
    board = resolve_board(board_name, caps)
    day = today()
    day_counts = read_counts().get(day, {})
    used = int(day_counts.get(board, 0)) if isinstance(day_counts, dict) else 0
    cap = int(caps[board])
    remaining = max(cap - used, 0)
    return {"board": board, "date": day, "used": used, "cap": cap, "remaining": remaining,
            "allowed": remaining > 0}


def _reached(data: dict) -> str:
    return (f"daily cap reached for {data['board']}: {data['used']}/{data['cap']} on {data['date']}. "
            "Stop for today or raise it with 'config set daily_caps.<board> <n>'.")


def cmd_check(args) -> Result:
    data = status(args.board)
    if not data["allowed"]:
        return Result(data=data, text="", error=_reached(data), exit_code=EXIT_VALIDATION)
    text = f"{data['board']}: {data['used']}/{data['cap']} used today, {data['remaining']} left."
    return Result(data=data, text=text)


def cmd_use(args) -> Result:
    data = status(args.board)
    if not data["allowed"]:
        return Result(data=data, text="", error=_reached(data), exit_code=EXIT_VALIDATION)
    counts = read_counts()
    day_counts = counts.get(data["date"]) if isinstance(counts.get(data["date"]), dict) else {}
    used = data["used"] + 1
    write_counts({**counts, data["date"]: {**day_counts, data["board"]: used}})
    updated = {**data, "used": used, "remaining": max(data["cap"] - used, 0),
               "allowed": data["cap"] - used > 0}
    if paths.db_path().exists():
        audit.log("caps.use", data["board"], details={"date": data["date"], "used": used, "cap": data["cap"]})
    text = f"{data['board']}: {used}/{data['cap']} used today, {updated['remaining']} left."
    return Result(data=updated, text=text)
