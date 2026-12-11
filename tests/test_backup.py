"""Database backups: `backup` verbs and automatic copies before bulk changes."""

from __future__ import annotations

import sqlite3

import pytest

from jobwise import backup, db, paths
from test_job_cli import JDS


def job_count(path) -> int:
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    finally:
        conn.close()


def test_create_list_and_restore(initialised, cli):
    made = cli("backup", "create", "--reason", "Before Test!", "--json")
    assert made.code == 0, made.out
    name = made.json["data"]["path"].replace("\\", "/").rsplit("/", 1)[-1]
    assert name.endswith("-before-test.db")
    assert cli("job", "add", "--text", JDS / "backend-remote-usd.md", "--json").code == 0
    assert job_count(paths.db_path()) == 1
    assert cli("backup", "restore", name, "--json").code == 1  # needs --yes
    restored = cli("backup", "restore", name, "--yes", "--json")
    assert restored.code == 0, restored.out
    assert job_count(paths.db_path()) == 0
    names = [b["name"] for b in cli("backup", "list", "--json").json["data"]]
    assert restored.json["data"]["previous_saved_as"] in names


@pytest.mark.parametrize("name", ["../jobwise.db", "jobwise.db", "jobwise-x-manual.db", ""])
def test_restore_refuses_other_files(initialised, cli, name):
    assert cli("backup", "restore", name, "--yes", "--json").code == 2


def test_keeps_only_the_newest(initialised):
    for index in range(backup.KEEP_BACKUPS + 3):
        backup.create(f"r{index}")
    kept = backup.list_backups()
    assert len(kept) == backup.KEEP_BACKUPS and kept[0]["name"].endswith("-r12.db")


def test_bulk_commands_back_up_first(initialised, cli, tmp_path):
    listing = tmp_path / "jobs.csv"
    listing.write_text("jd_file,company,title\njd.md,Example Co,Engineer\n", encoding="utf-8")
    (tmp_path / "jd.md").write_text((JDS / "backend-remote-usd.md").read_text(encoding="utf-8"), encoding="utf-8")
    result = cli("job", "import", str(listing), "--json")
    assert result.code == 0, result.out
    assert result.json["data"]["backup"].endswith("-job-import.db")
    assert cli("job", "dedup", "--dry-run", "--json").json["data"]["backup"] is None


def test_not_initialised(jp_env, cli):
    assert cli("backup", "list", "--json").code == 4
    assert backup.create() is None


def test_restoring_the_oldest_backup_keeps_it_working(initialised, cli):
    for index in range(backup.KEEP_BACKUPS):
        backup.create(f"r{index}")
    oldest = backup.list_backups()[-1]["name"]
    result = cli("backup", "restore", oldest, "--yes", "--json")
    assert result.code == 0, result.out + result.err
    assert len(backup.list_backups()) == backup.KEEP_BACKUPS


def test_delete_all_covers_backups_and_watchlist():
    for item in (backup.BACKUP_FOLDER, "watchlist.json", "letters"):
        assert item in paths.WORKSPACE_DATA_ITEMS
