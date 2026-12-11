"""SQLite access: connection, migrations runner and row helpers.

Only the jobpilot CLI writes to the database (architecture.md section 2).

* `connect()` opens <workspace>/jobpilot.db with foreign keys on and WAL mode, and
  applies pending migrations from migrations/NNN_*.sql (tracked in schema_meta).
* `insert`, `update`, `get` and `query` accept an optional ``conn``. Without one they
  open a connection, commit and close it.
* Values that are dicts or lists are stored as JSON text. `created_at` and
  `updated_at` are filled in automatically when the table has those columns.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

from . import paths
from .output import LockedFileError, NotInitialisedError, ValidationError

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d+)_[A-Za-z0-9_\-]+\.sql$")
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
BUSY_TIMEOUT_SECONDS = 10.0


def utc_now() -> str:
    """Current time as ISO-8601 UTC text, e.g. 2026-01-31T09:15:00Z."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def migration_files() -> list[tuple[int, Path]]:
    """Return (version, path) for every migration file, in version order."""
    found = []
    for path in MIGRATIONS_DIR.glob("*.sql"):
        match = _MIGRATION_RE.match(path.name)
        if match:
            found.append((int(match.group(1)), path))
    found.sort(key=lambda item: item[0])
    versions = [version for version, _ in found]
    if len(versions) != len(set(versions)):
        raise ValidationError("duplicate migration version numbers in " + str(MIGRATIONS_DIR))
    return found


def latest_version() -> int:
    files = migration_files()
    return files[-1][0] if files else 0


def schema_version(conn: sqlite3.Connection) -> int:
    """Highest applied migration version (0 for an empty database)."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'"
    ).fetchone()
    if not exists:
        return 0
    row = conn.execute("SELECT MAX(version) FROM schema_meta").fetchone()
    return int(row[0] or 0)


def applied_versions(conn: sqlite3.Connection) -> set[int]:
    """Every migration version recorded in schema_meta."""
    if schema_version(conn) == 0:
        return set()
    return {int(row[0]) for row in conn.execute("SELECT version FROM schema_meta")}


def pending_migrations(conn: sqlite3.Connection) -> list[int]:
    """Versions not yet applied, including gaps below the current maximum."""
    done = applied_versions(conn)
    return [version for version, _ in migration_files() if version not in done]


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Apply pending migrations in order; return the versions applied."""
    applied = []
    done = applied_versions(conn)
    for version, path in migration_files():
        if version in done:
            continue
        script = path.read_text(encoding="utf-8")
        # The version row is written in the same transaction as the migration itself.
        record = f"INSERT INTO schema_meta (version, applied_at) VALUES ({int(version)}, '{utc_now()}');"
        try:
            conn.executescript("BEGIN;\n" + script + "\n" + record + "\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.rollback()
            raise
        applied.append(version)
    return applied


def connect(
    workspace: str | os.PathLike | None = None,
    *,
    create: bool = False,
    migrate_schema: bool = True,
) -> sqlite3.Connection:
    """Open the workspace database.

    Raises NotInitialisedError (exit 4) when the database does not exist and
    ``create`` is False. Rows come back as sqlite3.Row.
    """
    path = paths.db_path(workspace)
    if not path.exists() and not create:
        raise NotInitialisedError(
            f"JobPilot is not initialised at {path.parent}: run 'jobpilot.py init'"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_SECONDS)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        if migrate_schema:
            migrate(conn)
    except BaseException as exc:
        conn.close()
        if isinstance(exc, sqlite3.OperationalError) and _is_lock_error(exc):
            raise LockedFileError(f"database is locked: {path}") from exc
        raise
    return conn


def _is_lock_error(exc: sqlite3.OperationalError) -> bool:
    text = str(exc).lower()
    return "locked" in text or "busy" in text


@contextmanager
def _use(conn: sqlite3.Connection | None) -> Iterator[sqlite3.Connection]:
    """Yield the given connection, or open/commit/close a fresh one."""
    if conn is not None:
        yield conn
        return
    own = connect()
    try:
        yield own
        own.commit()
    finally:
        own.close()


def table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [row[0] for row in rows]


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    _check_table(conn, table)
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]


def _check_table(conn: sqlite3.Connection, table: str) -> None:
    if not _IDENT_RE.match(table) or table not in table_names(conn):
        raise ValidationError(f"unknown table: {table}")


def _prepare(conn: sqlite3.Connection, table: str, values: dict[str, Any]) -> dict[str, Any]:
    known = columns(conn, table)
    unknown = [key for key in values if key not in known]
    if unknown:
        raise ValidationError(f"unknown column(s) for {table}: {', '.join(sorted(unknown))}")
    return {key: _to_sql(value) for key, value in values.items()}


def _to_sql(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return int(value)
    return value


def insert(table: str, values: dict[str, Any], *, conn: sqlite3.Connection | None = None) -> int:
    """Insert a row and return its id."""
    with _use(conn) as db:
        row = dict(values)
        known = columns(db, table)
        now = utc_now()
        for stamp in ("created_at", "updated_at"):
            if stamp in known and row.get(stamp) is None:
                row[stamp] = now
        row = _prepare(db, table, row)
        names = ", ".join(f'"{key}"' for key in row)
        marks = ", ".join("?" for _ in row)
        try:
            cursor = db.execute(f'INSERT INTO "{table}" ({names}) VALUES ({marks})', tuple(row.values()))
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"{table}: {exc}") from exc
        return int(cursor.lastrowid)


def update(
    table: str, row_id: int, values: dict[str, Any], *, conn: sqlite3.Connection | None = None
) -> int:
    """Update a row by id and return the number of rows changed (0 or 1)."""
    if not values:
        return 0
    with _use(conn) as db:
        row = dict(values)
        if "updated_at" in columns(db, table) and "updated_at" not in row:
            row["updated_at"] = utc_now()
        row.pop("id", None)
        row = _prepare(db, table, row)
        assignments = ", ".join(f'"{key}" = ?' for key in row)
        try:
            cursor = db.execute(
                f'UPDATE "{table}" SET {assignments} WHERE id = ?', (*row.values(), row_id)
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"{table}: {exc}") from exc
        return int(cursor.rowcount)


def get(table: str, row_id: int, *, conn: sqlite3.Connection | None = None) -> dict | None:
    """Return a row as a dict, or None."""
    with _use(conn) as db:
        _check_table(db, table)
        row = db.execute(f'SELECT * FROM "{table}" WHERE id = ?', (row_id,)).fetchone()
        return dict(row) if row else None


def query(
    sql: str, params: Sequence[Any] | dict[str, Any] = (), *, conn: sqlite3.Connection | None = None
) -> list[dict]:
    """Run SQL with bound parameters and return rows as dicts."""
    with _use(conn) as db:
        cursor = db.execute(sql, params)
        if cursor.description is None:
            return []
        return [dict(row) for row in cursor.fetchall()]


def loads(value: str | None, default: Any = None) -> Any:
    """Decode a *_json column value (None and bad JSON give ``default``)."""
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default
