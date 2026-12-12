"""SessionStart status note (scripts/jobwise/hooks/session_note.py)."""

from __future__ import annotations

from datetime import timedelta

from jobwise import db, paths
from jobwise.hooks import session_note
from jobwise.tracker import dates
from test_job_cli import add


def run(capsys) -> str:
    assert session_note.main() == 0
    return capsys.readouterr().out.strip()


def test_silent_when_not_initialised(jp_env, capsys):
    assert run(capsys) == ""


def test_silent_when_nothing_is_due(initialised, capsys):
    assert run(capsys) == ""


def test_reports_unscored_jobs_follow_ups_and_interviews(initialised, cli, capsys):
    job = add(cli, "backend-remote-usd.md")["id"]
    conn = db.connect()
    try:
        app = db.insert("applications", {"job_id": job, "channel": "manual", "status": "applied",
                                         "follow_up_date": dates.today().isoformat()}, conn=conn)
        soon = (dates.today() + timedelta(days=1)).isoformat() + "T10:00:00Z"
        db.insert("interviews", {"application_id": app, "stage": "technical", "scheduled_at": soon,
                                 "questions_json": []}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    text = run(capsys)
    assert "1 interview(s)" in text and "1 follow-up(s) due" in text and "1 saved job(s) not scored" in text
    assert "/jobwise:next" in text


def test_can_be_turned_off(initialised, cli, capsys):
    add(cli, "backend-remote-usd.md")
    paths.save_config({**paths.read_config_file(), "session_note": False})
    assert run(capsys) == ""


def test_reminds_when_watchlist_not_run_today(initialised, cli, capsys):
    assert cli("watch", "add", "greenhouse", "examplecorp", "--json").code == 0
    assert "watched boards not checked today" in run(capsys)


def test_note_opens_the_database_read_only(initialised, cli, capsys, monkeypatch):
    add(cli, "backend-remote-usd.md")
    opened = []
    real_connect = session_note.sqlite3.connect
    monkeypatch.setattr(session_note.sqlite3, "connect",
                        lambda target, **kw: opened.append((target, kw)) or real_connect(target, **kw))
    assert "not scored" in run(capsys)
    assert opened and opened[0][0].endswith("?mode=ro") and opened[0][1]["uri"] is True
