"""`caps check <board>` and `caps use <board>`: daily application caps (package C).

Counters live in ``<state>/daily-caps.json`` keyed by the local date::

    {"2026-12-11": {"naukri": 3, "ats": 1}}

Limits come from config ``daily_caps``. ATS names (greenhouse, lever, ashby, workday,
company_site) share the ``ats`` cap. ``check`` is the gate: it exits 2 when the cap is
reached. ``use`` records an application the user already submitted, so it always counts
(the result says whether more are allowed today).
"""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .. import audit, paths
from ..cli import group_parser
from ..fsutil import write_json_atomic
from ..output import EXIT_VALIDATION, LockedFileError, Result, ValidationError
from ..tracker import dates

CAPS_FILENAME = "daily-caps.json"
KEEP_DAYS = 14
LOCK_TIMEOUT_SECONDS = 5.0
LOCK_RETRY_SECONDS = 0.05
LOCK_STALE_SECONDS = 30.0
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
    use = verbs.add_parser("use", help="count one application the user submitted today")
    use.add_argument("board")
    use.set_defaults(func=cmd_use)


def caps_path() -> Path:
    return paths.state_dir() / CAPS_FILENAME


def today() -> str:
    """The local date as YYYY-MM-DD (caps reset at local midnight)."""
    return dates.today().isoformat()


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
    write_json_atomic(caps_path(), recent, sort_keys=True)


def lock_path() -> Path:
    return caps_path().with_name(CAPS_FILENAME + ".lock")


def _take_lock(path: Path) -> bool:
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.close(fd)
    return True


def _clear_stale(path: Path) -> None:
    try:
        if time.time() - path.stat().st_mtime > LOCK_STALE_SECONDS:
            path.unlink()
    except OSError:
        pass  # the other process released it, or it cannot be checked: retry anyway


@contextmanager
def counter_lock() -> Iterator[None]:
    """Hold an exclusive lock file so two `caps use` runs cannot lose a count."""
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    while not _take_lock(path):
        _clear_stale(path)
        if time.monotonic() > deadline:
            raise LockedFileError(f"the daily caps file is locked by another Jobwise run: {path}")
        time.sleep(LOCK_RETRY_SECONDS)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def _cap_value(caps: dict, board: str) -> int:
    raw = caps[board]
    try:
        if isinstance(raw, bool):
            raise ValueError(raw)
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            f"daily_caps.{board} must be a whole number, got {raw!r}: "
            f"fix it with 'config set daily_caps.{board} <n>'") from exc


def _used(day_counts, board: str) -> int:
    if not isinstance(day_counts, dict):
        return 0
    try:
        return int(day_counts.get(board, 0))
    except (TypeError, ValueError):
        return 0


def effective_caps(config: dict, autopilot: bool = False) -> dict:
    """``daily_caps``; for Autopilot batches (``autopilot`` and run_mode autopilot) each
    board gets the higher of it and ``autopilot_caps``. Manual applies keep ``daily_caps``."""
    caps = config.get("daily_caps") or {}
    if not isinstance(caps, dict):
        raise ValidationError("config daily_caps must be an object such as {\"naukri\": 20}")
    raised = config.get("autopilot_caps") or {}
    if not autopilot or config.get("run_mode") != "autopilot" or not isinstance(raised, dict):
        return caps
    merged = dict(caps)
    for board, value in raised.items():
        try:
            merged[board] = max(int(value), int(caps.get(board, 0)))
        except (TypeError, ValueError):
            continue
    return merged


def status(board_name: str, autopilot: bool = False) -> dict:
    caps = effective_caps(paths.load_config(), autopilot)
    board = resolve_board(board_name, caps)
    day = today()
    used = _used(read_counts().get(day, {}), board)
    cap = _cap_value(caps, board)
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
    updated = record_use(args.board)
    text = f"{updated['board']}: {updated['used']}/{updated['cap']} used today, {updated['remaining']} left."
    return Result(data=updated, text=text)


def record_use(board_name: str, autopilot: bool = False) -> dict:
    """Count one submitted application against today's cap for ``board_name``."""
    with counter_lock():
        data = status(board_name, autopilot)
        counts = read_counts()
        day_counts = counts.get(data["date"]) if isinstance(counts.get(data["date"]), dict) else {}
        used = data["used"] + 1
        write_counts({**counts, data["date"]: {**day_counts, data["board"]: used}})
    updated = {**data, "used": used, "remaining": max(data["cap"] - used, 0),
               "allowed": data["cap"] - used > 0}
    if paths.db_path().exists():
        audit.log("caps.use", data["board"], details={"date": data["date"], "used": used, "cap": data["cap"]})
    return updated
