"""`backup` group: create, list and restore database backups (see jobwise/backup.py)."""

from __future__ import annotations

from .. import audit, backup, db
from ..output import Result, UsageError
from ..cli import group_parser


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "backup", "back up or restore the database")
    create = verbs.add_parser("create", help="copy the database now")
    create.add_argument("--reason", default="manual", help="short word kept in the file name")
    create.set_defaults(func=cmd_create)
    list_ = verbs.add_parser("list", help="backups, newest first")
    list_.set_defaults(func=cmd_list)
    restore = verbs.add_parser("restore", help="replace the database with a backup (current one is backed up first)")
    restore.add_argument("name", help="backup file name from 'backup list'")
    restore.add_argument("--yes", action="store_true", help="confirm the restore")
    restore.set_defaults(func=cmd_restore)


def cmd_create(args) -> Result:
    db.connect().close()  # exit 4 when not initialised
    path = backup.create(args.reason)
    return Result(data={"path": str(path)}, text=f"Backed up to {path}")


def cmd_list(args) -> Result:
    db.connect().close()
    items = backup.list_backups()
    text = "\n".join(f"{item['name']}  {item['bytes']} bytes" for item in items) or "No backups yet."
    return Result(data=items, text=text)


def cmd_restore(args) -> Result:
    db.connect().close()
    if not args.yes:
        raise UsageError("restore replaces the current database: run again with --yes to confirm")
    done = backup.restore(args.name)
    audit.log("backup.restore", args.name, details=done)
    return Result(data=done, text=f"Restored {done['restored']}; the previous database is {done['previous_saved_as']}")
