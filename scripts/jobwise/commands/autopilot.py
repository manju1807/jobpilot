"""`autopilot` command group: run mode, criteria, batches and items.

* ``autopilot status`` - run mode, criteria, extension readiness and the open batch.
* ``autopilot on`` / ``autopilot off`` - switch ``run_mode`` (safe is the default; off
  also ends a running batch).
* ``autopilot setup`` - finalise the search criteria (``status`` shows them).
* ``autopilot propose|approve|batch|end`` - a batch of company-portal applications.
* ``autopilot start|done`` - work through one item of an approved batch.

See ``jobwise/autopilot/batch.py`` for the gates and ``security/autopilot_gate.py`` for
what an approved batch lets the browser guard skip.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .. import audit, db, paths
from ..autopilot import batch as batches
from ..autopilot import criteria
from ..autopilot import session as autopilot_session
from ..cli import group_parser
from ..output import CliError, Result, UsageError, ValidationError
from . import caps

CAP_BOARDS = ("ats", "linkedin", "naukri")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "autopilot", "Autopilot mode: apply on company portals after one batch approval")
    verbs.add_parser("status", help="show run mode, criteria, extension and the open batch").set_defaults(func=cmd_status)
    verbs.add_parser("on", help="switch run_mode to autopilot (needs finalised criteria)").set_defaults(func=cmd_on)
    verbs.add_parser("off", help="switch back to safe mode and end any running batch").set_defaults(func=cmd_off)
    _register_setup(verbs)
    _register_batch(verbs)
    _register_item(verbs)


def _register_setup(verbs) -> None:
    setup = verbs.add_parser("setup", help="finalise the Autopilot search criteria (replaces earlier ones)")
    setup.add_argument("--role", action="append", required=True, help="target role (repeat for more)")
    setup.add_argument("--location", action="append", help="preferred location (repeat for more)")
    setup.add_argument("--work-mode", choices=criteria.WORK_MODES, default="any")
    setup.add_argument("--min-salary", type=int, help="lowest yearly salary to accept, in your currency")
    setup.add_argument("--exclude-company", action="append", help="company to skip (repeat for more)")
    setup.add_argument("--batch-size", type=int, default=criteria.DEFAULT_BATCH_SIZE,
                       help=f"most applications per batch (1-{criteria.MAX_BATCH_SIZE})")
    setup.add_argument("--board", action="append", choices=criteria.BOARDS,
                       help="also submit on this job board after the user accepted its terms warning (repeat)")
    setup.set_defaults(func=cmd_setup)
    boards = verbs.add_parser("boards", help="show, add or remove the job boards Autopilot submits on "
                                             "(keeps the other criteria)")
    boards.add_argument("--add", action="append", choices=criteria.BOARDS, default=[],
                        help="submit on this board too, after the user accepted its terms warning (repeat)")
    boards.add_argument("--remove", action="append", choices=criteria.BOARDS, default=[],
                        help="stop submitting on this board (repeat)")
    boards.set_defaults(func=cmd_boards)


def _register_batch(verbs) -> None:
    propose = verbs.add_parser("propose", help="build a batch from jobs that pass every Autopilot gate")
    propose.add_argument("--jobs", required=True, help="comma-separated job ids, best first")
    propose.add_argument("--apply-url", action="append", default=[], metavar="JOB=URL",
                         help="the company's application page for a job (repeat for more)")
    propose.set_defaults(func=cmd_propose)
    approve = verbs.add_parser("approve", help="record the user's one approval for every item in a batch")
    approve.add_argument("id", type=int)
    approve.add_argument("--hours", type=int, default=batches.DEFAULT_HOURS,
                         help=f"how long the approval lasts (1-{batches.MAX_HOURS}, default {batches.DEFAULT_HOURS})")
    approve.set_defaults(func=cmd_approve)
    batch = verbs.add_parser("batch", help="show a batch and its items (default: the open one)")
    batch.add_argument("id", type=int, nargs="?")
    batch.set_defaults(func=cmd_batch)
    end = verbs.add_parser("end", help="close a batch; queued items are skipped")
    end.add_argument("id", type=int, nargs="?")
    end.set_defaults(func=cmd_end)


def _register_item(verbs) -> None:
    start = verbs.add_parser("start", help="mark a batch item in progress (the guard then knows its portal)")
    start.add_argument("id", type=int, help="item id")
    start.add_argument("--portal-url", metavar="URL",
                       help="the applicant-tracking system page the company site hands over to, if any")
    start.set_defaults(func=cmd_start)
    done = verbs.add_parser("done", help="record how a batch item ended and add it to the tracker")
    done.add_argument("id", type=int, help="item id")
    done.add_argument("--result", required=True, choices=batches.FINISH_RESULTS)
    done.add_argument("--reason", help="why it was parked, skipped or failed (required for those)")
    done.set_defaults(func=cmd_done)


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _save_config(updates: dict) -> dict:
    config = paths.load_config()
    paths.save_config({**paths.read_config_file(), **updates})
    if paths.db_path().exists():
        for key, value in updates.items():
            audit.log("config.set", key, details={"old": config.get(key), "new": value})
    return paths.load_config()


# ------------------------------------------------------------------------ mode


def _extension_state(config: dict) -> dict:
    loaded = bool(config.get("extension_path")) and config.get("browser_backend") == "playwright"
    hint = None if loaded else ("Load the built-in autofill extension with /jobwise:add-extension: "
                                "Autopilot uses it on company portals.")
    return {"loaded": loaded, "path": config.get("extension_path"), "hint": hint}


def cmd_status(_args) -> Result:
    config = paths.load_config()
    value = config.get("autopilot")
    data = {"run_mode": config.get("run_mode", "safe"), "criteria": value,
            "criteria_ready": batches.criteria_ready(config), "extension": _extension_state(config),
            "boards": list((value or {}).get("boards") or []) if isinstance(value, dict) else [],
            "boards_hint": criteria.boards_hint(value), "batch": None}
    if paths.db_path().exists():
        with _connection() as conn:
            open_batch = batches.open_batch(conn)
            data["batch"] = batches.summary(conn, open_batch) if open_batch else None
    lines = [f"Run mode: {data['run_mode']}",
             f"Criteria: {'finalised' if data['criteria_ready'] else 'not set'}",
             f"Autofill extension: {'loaded' if data['extension']['loaded'] else 'not loaded'}",
             f"Boards: {', '.join(data['boards']) or 'none (company portals only)'}"]
    if data["boards_hint"]:
        lines.append(data["boards_hint"])
    if data["batch"]:
        b = data["batch"]["batch"]
        lines.append(f"Open batch {b['id']}: {b['status']}, {data['batch']['counts']}")
    return Result(data=data, text="\n".join(lines))


def cmd_on(_args) -> Result:
    config = paths.load_config()
    if not batches.criteria_ready(config):
        raise ValidationError("Autopilot needs finalised criteria: run /jobwise:autopilot "
                              "(or 'autopilot setup') first")
    _save_config({"run_mode": "autopilot"})
    extension = _extension_state(config)
    text = "Autopilot is on. Safe mode is off until you run 'autopilot off'."
    return Result(data={"run_mode": "autopilot", "extension": extension},
                  text=text + (f"\n{extension['hint']}" if extension["hint"] else ""))


def end_open_batch() -> int | None:
    """End the open batch, if any, and remove every Autopilot file; return its id."""
    ended = None
    if paths.db_path().exists():
        with _connection() as conn:
            open_batch = batches.open_batch(conn)
            if open_batch:
                ended = batches.end(conn, open_batch["id"])["batch"]["id"]
    autopilot_session.clear_all()
    return ended


def cmd_off(_args) -> Result:
    _save_config({"run_mode": "safe"})
    ended = end_open_batch()
    text = "Safe mode is on: every submit is yours again." + (f" Ended batch {ended}." if ended else "")
    return Result(data={"run_mode": "safe", "ended_batch": ended}, text=text)


# -------------------------------------------------------------------- criteria


def cmd_setup(args) -> Result:
    value = criteria.build(roles=args.role, locations=args.location, work_mode=args.work_mode,
                           min_salary=args.min_salary, exclude_companies=args.exclude_company,
                           batch_size=args.batch_size, finalized_at=db.utc_now(), boards=args.board)
    problem = criteria.problem(value)
    if problem:
        raise ValidationError(problem)
    _save_config({"autopilot": value})
    return Result(data={"autopilot": value}, text="Autopilot criteria saved: " + ", ".join(value["roles"]))


def cmd_boards(args) -> Result:
    config = paths.load_config()
    if not batches.criteria_ready(config):
        raise ValidationError("Autopilot needs finalised criteria first: run /jobwise:autopilot "
                              "(or 'autopilot setup')")
    current = config["autopilot"]
    value = criteria.with_boards(current, add=args.add, remove=args.remove)
    if value["boards"] != (current.get("boards") or []):
        _save_config({"autopilot": value})
    hint = criteria.boards_hint(value)
    text = "Autopilot boards: " + (", ".join(value["boards"]) or "none (company portals only)")
    return Result(data={"boards": value["boards"], "boards_hint": hint},
                  text=text + (f"\n{hint}" if hint else ""))


# ----------------------------------------------------------------------- batch


def _job_ids(raw: str) -> list[int]:
    try:
        ids = [int(part) for part in raw.split(",") if part.strip()]
    except ValueError as exc:
        raise UsageError("--jobs must be comma-separated job ids such as 3,7,12") from exc
    if not ids or any(i < 1 for i in ids):
        raise UsageError("--jobs must list at least one job id of 1 or more")
    return ids


def _apply_urls(pairs: list[str]) -> dict[int, str]:
    urls = {}
    for pair in pairs:
        job, sep, url = pair.partition("=")
        if not sep or not job.strip().isdigit() or not url.strip():
            raise UsageError(f"--apply-url must look like 12=https://company.example/jobs/12/apply, got {pair!r}")
        urls[int(job)] = url.strip()
    return urls


def _batch_text(data: dict) -> str:
    batch = data["batch"]
    lines = [f"Batch {batch['id']} ({batch['status']}):"]
    lines += [f"  item {i['id']}: job {i['job_id']} {i['company'] or '?'} - {i['title'] or '?'} "
              f"on {i['apply_host']} [{i['status']}]" for i in data["items"]]
    lines += [f"  not included: job {e['job_id']} - {e['reason']}" for e in data.get("excluded", [])]
    return "\n".join(lines)


def cmd_propose(args) -> Result:
    config = paths.load_config()
    if not batches.criteria_ready(config):
        raise ValidationError("set the Autopilot criteria first: 'autopilot setup'")
    room = {board: _room(board) for board in CAP_BOARDS}
    if not any(room.values()):
        raise ValidationError("today's caps are used up on every board: try again tomorrow")
    with _connection() as conn:
        data = batches.propose(conn, _job_ids(args.jobs), _apply_urls(args.apply_url), room,
                               config["autopilot"]["batch_size"])
    return Result(data=data, text=_batch_text(data))


def cmd_approve(args) -> Result:
    with _connection() as conn:
        data = batches.approve(conn, args.id, args.hours)
    return Result(data=data, text=_batch_text(data) + f"\nApproved until {data['batch']['expires_at']}.")


def cmd_batch(args) -> Result:
    with _connection() as conn:
        data = batches.summary(conn, batches.get_batch(conn, args.id))
    return Result(data=data, text=_batch_text(data))


def cmd_end(args) -> Result:
    with _connection() as conn:
        data = batches.end(conn, args.id)
    return Result(data=data, text=_batch_text(data))


# ------------------------------------------------------------------------ item


def _room(board: str) -> int:
    """Today's applications left on ``board`` for Autopilot; 0 when the board has no cap."""
    try:
        return caps.status(board, autopilot=True)["remaining"]
    except ValidationError:
        return 0


def cmd_start(args) -> Result:
    with _connection() as conn:
        item = db.get("autopilot_items", args.id, conn=conn)
        board = batches.board_of(item["apply_host"]) if item else None
        if board and _room(board) < 1:
            raise ValidationError(f"today's {board} cap is used up: park the item or try again tomorrow")
        data = batches.start_item(conn, args.id, args.portal_url)
    return Result(data=data, text=f"Item {args.id} in progress: open {data['apply_url']}")


def cmd_done(args) -> Result:
    with _connection() as conn:
        data = batches.finish_item(conn, args.id, args.result, args.reason)
    board = data.pop("count_cap")
    if board:
        try:  # after the commit: it writes its own audit row
            data["caps"] = caps.record_use(board, autopilot=True)
        except (CliError, OSError) as exc:
            data["warning"] = f"{data['warning'] or ''} Daily cap not counted: {exc}. Run 'caps use {board}'.".strip()
    text = f"Item {args.id}: {args.result}."
    if data["application_id"]:
        text += f" Tracker entry {data['application_id']}."
    if data["warning"]:
        text += f" Warning: {data['warning']}"
    return Result(data=data, text=text + f" {data['queued_left']} left in the batch.")
