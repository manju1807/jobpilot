"""`watch` group: a watchlist of public company job boards, checked with `watch run`.

`watch run` loads every board's public feed (Greenhouse, Lever, Ashby), saves new
matching jobs like `job feed`, and records the run date; /jobwise:next and the session
note remind the user when it has not run today.
"""

from __future__ import annotations

from argparse import Namespace

from .. import db
from ..cli import group_parser
from ..jobs import feeds, watchlist
from ..output import CliError, Result
from ..tracker import dates
from .job import DEFAULT_FEED_LIMIT, _check_limit, _save_feed_jobs


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "watch", "watch public company job boards for new openings")
    add = verbs.add_parser("add", help="watch a public Greenhouse, Lever or Ashby board")
    add.add_argument("kind", choices=feeds.FEEDS)
    add.add_argument("board", help="board token / company slug, e.g. acmeco")
    add.add_argument("--filter", dest="keyword", help="keep jobs whose title or location has a keyword (comma = any)")
    add.add_argument("--company", help="company name to record (default: the board name)")
    add.set_defaults(func=cmd_add)
    list_ = verbs.add_parser("list", help="watched boards and the last run date")
    list_.set_defaults(func=cmd_list)
    remove = verbs.add_parser("remove", help="stop watching a board")
    remove.add_argument("kind", choices=feeds.FEEDS)
    remove.add_argument("board")
    remove.set_defaults(func=cmd_remove)
    run = verbs.add_parser("run", help="check every watched board and save new matching jobs")
    run.add_argument("--limit", type=int, default=DEFAULT_FEED_LIMIT,
                     help=f"most jobs to save per board (default {DEFAULT_FEED_LIMIT})")
    run.add_argument("--dry-run", action="store_true", help="show what would be saved")
    run.set_defaults(func=cmd_run)


def cmd_add(args) -> Result:
    db.connect().close()
    entry, created = watchlist.add({"kind": args.kind, "board": args.board, "filter": args.keyword,
                                    "company": args.company})
    verb = "Watching" if created else "Updated"
    return Result(data={**entry, "created": created}, text=f"{verb} {entry['kind']}/{entry['board']}")


def cmd_list(args) -> Result:
    db.connect().close()
    data = watchlist.load()
    lines = [f"{b['kind']}/{b['board']}" + (f"  filter: {b['filter']}" if b["filter"] else "") for b in data["boards"]]
    lines.append(f"last run: {data['last_run'] or 'never'}")
    return Result(data=data, text="\n".join(lines) if data["boards"] else "No boards watched yet.")


def cmd_remove(args) -> Result:
    db.connect().close()
    removed = watchlist.remove(args.kind, args.board)
    return Result(data={"removed": removed}, text=("Removed " if removed else "Not watched: ") + f"{args.kind}/{args.board}")


def _run_board(entry: dict, limit: int, dry_run: bool) -> dict:
    base = {"kind": entry["kind"], "board": entry["board"]}
    try:
        loaded = feeds.load_feed(entry["kind"], entry["board"], keyword=entry["filter"], limit=limit,
                                 company=entry["company"])
    except CliError as exc:
        return {**base, "error": str(exc)}
    if dry_run:
        return {**base, "matched": loaded["matched"], "would_save": len(loaded["jobs"])}
    args = Namespace(kind=entry["kind"], board=entry["board"], keyword=entry["filter"])
    added, existing = _save_feed_jobs(loaded["jobs"], args)
    return {**base, "matched": loaded["matched"], "added": added, "existing": existing}


def cmd_run(args) -> Result:
    _check_limit(args.limit)
    db.connect().close()
    boards = watchlist.load()["boards"]
    results = [_run_board(entry, args.limit, args.dry_run) for entry in boards]
    if not args.dry_run and any("error" not in r for r in results):
        watchlist.mark_run(dates.today().isoformat())
    added = sum(len(r.get("added", [])) for r in results)
    lines = [f"{r['kind']}/{r['board']}: {_outcome(r)}" for r in results]
    data = {"dry_run": bool(args.dry_run), "boards": results, "added": added}
    return Result(data=data, text="\n".join(lines) or "No boards watched yet: add one with 'watch add'.")


def _outcome(result: dict) -> str:
    if "error" in result:
        return f"error: {result['error']}"
    if "would_save" in result:
        return f"{result['would_save']} would be saved"
    return f"{len(result['added'])} new"
