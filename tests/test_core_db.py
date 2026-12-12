"""db.py and migrations/001_init.sql (architecture.md section 8)."""

from __future__ import annotations

import json
import shutil
import sqlite3

import pytest

from jobwise import audit, db, paths
from jobwise.output import NotInitialisedError, ValidationError

SECTION_8_COLUMNS = {
    "schema_meta": {"version", "applied_at"},
    "candidate_facts": {"id", "key", "value_json", "provenance", "source", "created_at", "updated_at"},
    "resumes": {"id", "label", "kind", "path", "sha256", "parent_id", "job_id", "created_at"},
    "jobs": {
        "id", "source", "source_job_id", "url", "company", "title", "location", "remote", "exp_min",
        "exp_max", "salary_text", "salary_min", "salary_max", "currency", "posted_text", "posted_at",
        "jd_text", "jd_hash", "dedup_key", "status", "first_seen", "last_seen",
    },
    "assessments": {
        "id", "job_id", "fit_score", "fit_band", "confidence", "matched_json", "missing_json",
        "evidence_json", "scam_risk", "scam_reasons_json", "assessed_by", "created_at",
    },
    "applications": {
        "id", "job_id", "date_applied", "channel", "status", "resume_id", "follow_up_date", "notes",
        "override_reason", "created_at", "updated_at",
    },
    "contacts": {"id", "name", "company", "role", "channel", "profile_url", "notes", "created_at"},
    "outreach": {
        "id", "contact_id", "job_id", "kind", "message", "channel", "status", "sent_at", "response",
        "created_at",
    },
    "interviews": {
        "id", "application_id", "stage", "scheduled_at", "questions_json", "notes", "feedback",
        "outcome", "created_at",
    },
    "offers": {
        "id", "application_id", "company", "fixed", "variable", "joining_bonus", "esops_text",
        "currency", "location", "notice_buyout", "notes", "created_at",
    },
    "audit_events": {"id", "ts", "actor", "action", "target", "approval", "result", "details_json"},
}


@pytest.fixture
def conn(jp_env):
    connection = db.connect(create=True)
    yield connection
    connection.close()


def _job(conn, **extra) -> int:
    values = {"source": "manual", "title": "Frontend Engineer", "company": "Example Labs",
              "first_seen": db.utc_now(), "last_seen": db.utc_now(), **extra}
    return db.insert("jobs", values, conn=conn)


def test_connect_without_init_raises_not_initialised(jp_env):
    with pytest.raises(NotInitialisedError) as info:
        db.connect()
    assert info.value.exit_code == 4


def test_all_section_8_tables_and_columns(conn):
    for table, expected in SECTION_8_COLUMNS.items():
        assert set(db.columns(conn, table)) == expected, table


def test_schema_version_recorded(conn):
    assert db.schema_version(conn) == db.latest_version() >= 2
    rows = db.query("SELECT version, applied_at FROM schema_meta ORDER BY version", conn=conn)
    assert [r["version"] for r in rows] == [v for v, _ in db.migration_files()]
    assert rows[0]["version"] == 1 and all(r["applied_at"].endswith("Z") for r in rows)
    assert db.pending_migrations(conn) == []


def test_migrate_is_idempotent(conn):
    assert db.migrate(conn) == []
    assert db.query("SELECT COUNT(*) AS n FROM schema_meta", conn=conn)[0]["n"] == len(db.migration_files())


def test_foreign_keys_and_wal(conn):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_new_migration_applied_in_order(jp_env, tmp_path, monkeypatch):
    migrations = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, migrations)
    (migrations / "900_add_tags.sql").write_text("ALTER TABLE jobs ADD COLUMN tags TEXT;", encoding="utf-8")
    (migrations / "910_add_more.sql").write_text("ALTER TABLE jobs ADD COLUMN extra TEXT;", encoding="utf-8")
    (migrations / "README.txt").write_text("ignored", encoding="utf-8")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)
    connection = db.connect(create=True)
    try:
        assert db.schema_version(connection) == 910
        assert {"tags", "extra"} <= set(db.columns(connection, "jobs"))
        versions = [r["version"] for r in db.query("SELECT version FROM schema_meta ORDER BY version", conn=connection)]
        assert versions == [v for v, _ in db.migration_files()]
        assert versions[-2:] == [900, 910]
    finally:
        connection.close()


def test_failed_migration_rolls_back(jp_env, tmp_path, monkeypatch):
    migrations = tmp_path / "migrations"
    shutil.copytree(db.MIGRATIONS_DIR, migrations)
    (migrations / "900_broken.sql").write_text(
        "CREATE TABLE half_done (id INTEGER);\nTHIS IS NOT SQL;", encoding="utf-8"
    )
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migrations)
    with pytest.raises(sqlite3.Error):
        db.connect(create=True)
    monkeypatch.setattr(db, "MIGRATIONS_DIR", db.Path(db.__file__).parent / "migrations")
    connection = db.connect(migrate_schema=False)
    try:
        assert db.schema_version(connection) == db.latest_version()
        assert "half_done" not in db.table_names(connection)
    finally:
        connection.close()


def test_connect_without_migrating_leaves_db_empty(jp_env):
    connection = db.connect(create=True, migrate_schema=False)
    try:
        assert db.schema_version(connection) == 0
        assert db.pending_migrations(connection) == [v for v, _ in db.migration_files()]
    finally:
        connection.close()


def test_insert_get_update_roundtrip(conn):
    fact_id = db.insert(
        "candidate_facts",
        {"key": "skills.react", "value_json": {"years": 4}, "provenance": "resume_extracted"},
        conn=conn,
    )
    row = db.get("candidate_facts", fact_id, conn=conn)
    assert json.loads(row["value_json"]) == {"years": 4}
    assert row["created_at"] == row["updated_at"]
    assert db.update("candidate_facts", fact_id, {"provenance": "user_confirmed"}, conn=conn) == 1
    assert db.get("candidate_facts", fact_id, conn=conn)["provenance"] == "user_confirmed"
    assert db.update("candidate_facts", 9999, {"source": "x"}, conn=conn) == 0
    assert db.update("candidate_facts", fact_id, {}, conn=conn) == 0


def test_helpers_open_their_own_connection(initialised):
    job_id = db.insert("jobs", {"title": "QA Engineer", "first_seen": db.utc_now(), "last_seen": db.utc_now()})
    assert db.get("jobs", job_id)["status"] == "new"
    db.update("jobs", job_id, {"status": "shortlisted"})
    rows = db.query("SELECT id, status FROM jobs WHERE status = ?", ("shortlisted",))
    assert rows == [{"id": job_id, "status": "shortlisted"}]
    assert db.get("jobs", 12345) is None


def test_booleans_and_lists_are_converted(conn):
    job_id = _job(conn, remote=True)
    assessment = db.insert(
        "assessments",
        {"job_id": job_id, "fit_score": 72.5, "fit_band": 3.9, "confidence": 0.8, "matched_json": ["react"]},
        conn=conn,
    )
    row = db.get("assessments", assessment, conn=conn)
    assert db.loads(row["matched_json"]) == ["react"]
    assert db.get("jobs", job_id, conn=conn)["remote"] == 1


@pytest.mark.parametrize(
    "table, values",
    [
        ("candidate_facts", {"key": "a", "value_json": "1", "provenance": "guessed"}),
        ("jobs", {"title": "x", "status": "maybe", "first_seen": "t", "last_seen": "t"}),
        ("jobs", {"title": "x", "remote": 2, "first_seen": "t", "last_seen": "t"}),
        ("resumes", {"path": "r.pdf", "kind": "draft"}),
        ("applications", {"status": "ghosted"}),
        ("outreach", {"status": "queued"}),
        ("audit_events", {"ts": "t", "actor": "user", "action": "x", "approval": "maybe"}),
    ],
)
def test_check_constraints(conn, table, values):
    with pytest.raises(ValidationError):
        db.insert(table, values, conn=conn)


@pytest.mark.parametrize(
    "values",
    [
        {"fit_score": 101}, {"fit_score": -1}, {"fit_band": 0.5}, {"fit_band": 5.5},
        {"confidence": 1.2}, {"scam_risk": "extreme"},
    ],
)
def test_assessment_ranges(conn, values):
    job_id = _job(conn)
    with pytest.raises(ValidationError):
        db.insert("assessments", {"job_id": job_id, **values}, conn=conn)


def test_null_scam_risk_allowed(conn):
    job_id = _job(conn)
    assert db.insert("assessments", {"job_id": job_id, "scam_risk": None}, conn=conn) > 0


def test_unique_fact_key(conn):
    db.insert("candidate_facts", {"key": "k", "value_json": "1", "provenance": "unknown"}, conn=conn)
    with pytest.raises(ValidationError):
        db.insert("candidate_facts", {"key": "k", "value_json": "2", "provenance": "unknown"}, conn=conn)


def test_foreign_key_violation(conn):
    with pytest.raises(ValidationError):
        db.insert("applications", {"job_id": 999, "status": "applied"}, conn=conn)


def test_unknown_table_and_column(conn):
    with pytest.raises(ValidationError):
        db.insert("nope", {"a": 1}, conn=conn)
    with pytest.raises(ValidationError):
        db.insert("jobs; DROP TABLE jobs", {"a": 1}, conn=conn)
    with pytest.raises(ValidationError):
        db.insert("contacts", {"name": "Asha Rao", "evil\"col": 1}, conn=conn)
    with pytest.raises(ValidationError):
        db.get("sqlite_master", 1, conn=conn)


def test_query_without_rows_returns_empty_list(conn):
    assert db.query("UPDATE jobs SET status = 'new' WHERE id = -1", conn=conn) == []


def test_loads_handles_bad_values():
    assert db.loads(None, []) == []
    assert db.loads("{bad", "fallback") == "fallback"
    assert db.loads('{"a": 1}') == {"a": 1}


def test_utc_now_format():
    stamp = db.utc_now()
    assert len(stamp) == 20 and stamp.endswith("Z") and stamp[10] == "T"


def test_audit_log_writes_db_and_jsonl(initialised):
    event_id = audit.log("job.add", "jobs/1", actor="skill:job-intake", approval="user", details={"n": 1})
    rows = audit.list_events(5)
    assert rows[0]["id"] == event_id and rows[0]["details"] == {"n": 1}
    lines = paths.audit_log_path().read_text(encoding="utf-8").splitlines()
    last = json.loads(lines[-1])
    assert last == {**{k: rows[0][k] for k in ("id", "ts", "actor", "action", "target", "approval", "result")},
                    "details": {"n": 1}}


@pytest.mark.parametrize("actor", ["root", "skill:", "agent:Bad Name", ""])
def test_audit_rejects_bad_actor(initialised, actor):
    with pytest.raises(ValidationError):
        audit.log("x", "y", actor=actor)


def test_audit_rejects_bad_approval_and_limit(initialised):
    with pytest.raises(ValidationError):
        audit.log("x", "y", approval="yes")
    with pytest.raises(ValidationError):
        audit.log("", "y")
    with pytest.raises(ValidationError):
        audit.list_events(0)


def test_migrate_applies_gap_below_current_max(tmp_path, monkeypatch):
    """A lower-numbered migration merged later still runs on an existing database."""
    import sqlite3

    from jobwise import db as db_module

    mig = tmp_path / "migrations"
    mig.mkdir()
    (mig / "001_a.sql").write_text(
        "CREATE TABLE schema_meta (version INTEGER PRIMARY KEY, applied_at TEXT);", encoding="utf-8"
    )
    (mig / "003_c.sql").write_text("CREATE TABLE c (id INTEGER);", encoding="utf-8")
    files = lambda: sorted(  # noqa: E731
        (int(p.name[:3]), p) for p in mig.glob("*.sql")
    )
    monkeypatch.setattr(db_module, "migration_files", files)
    conn = sqlite3.connect(":memory:")
    assert db_module.migrate(conn) == [1, 3]
    (mig / "002_b.sql").write_text("CREATE TABLE b (id INTEGER);", encoding="utf-8")
    assert db_module.pending_migrations(conn) == [2]
    assert db_module.migrate(conn) == [2]
    assert db_module.pending_migrations(conn) == []
