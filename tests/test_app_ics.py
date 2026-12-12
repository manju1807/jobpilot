"""`app export --ics`: follow-up reminders and interviews as iCalendar. Fictional data only."""

from __future__ import annotations

from datetime import datetime, timezone

from jobwise import audit, db
from jobwise.tracker import ics

FUTURE_INTERVIEW = "2099-01-05T10:00Z"
PAST_INTERVIEW = "2020-01-05T10:00Z"
FOLLOW_UP = "2099-01-02"
LONG_TITLE = "Principal Platform Engineer " + "Distributed Systems " * 5
NOW = datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc)


def make_job(**values) -> int:
    now = db.utc_now()
    row = {"source": "naukri", "company": "Acme Widgets", "title": "Frontend Engineer",
           "status": "new", "first_seen": now, "last_seen": now, **values}
    return db.insert("jobs", row)


def add_app(cli, job: int, *extra: str) -> int:
    result = cli("app", "add", "--job", job, "--channel", "naukri", "--follow-up", FOLLOW_UP,
                 "--override-reason", "test", *extra, "--json")
    assert result.code == 0, result.out + result.err
    return result.json["data"]["application"]["id"]


def add_interview(cli, app_id: int, when: str, stage: str = "technical 1", notes: str = "") -> None:
    args = ["interview", "add", "--application", app_id, "--stage", stage, "--scheduled-at", when]
    result = cli(*args, *(["--notes", notes] if notes else []))
    assert result.code == 0, result.out + result.err


def export(cli, path) -> dict:
    result = cli("app", "export", "--ics", path, "--json")
    assert result.code == 0, result.out + result.err
    return result.json["data"]


def unfold(raw: bytes) -> list[str]:
    return raw.decode("utf-8").replace("\r\n ", "").split("\r\n")


# --------------------------------------------------------------------------- CLI


def test_export_writes_follow_up_and_upcoming_interview(initialised, cli, tmp_path):
    app_id = add_app(cli, make_job())
    add_interview(cli, app_id, FUTURE_INTERVIEW, notes="private salary notes")
    add_interview(cli, app_id, PAST_INTERVIEW, stage="old screen")
    path = tmp_path / "out" / "jobwise.ics"

    data = export(cli, path)

    assert data == {"path": str(path.resolve()), "events": 2, "follow_ups": 1, "interviews": 1}
    lines = unfold(path.read_bytes())
    assert f"UID:jobwise-followup-{app_id}@jobwise.local" in lines
    assert "DTSTART;VALUE=DATE:20990102" in lines
    assert "DTEND;VALUE=DATE:20990103" in lines
    assert "SUMMARY:Follow up: Frontend Engineer at Acme Widgets" in lines
    assert "UID:jobwise-interview-1@jobwise.local" in lines
    assert "DTSTART:20990105T100000Z" in lines and "DTEND:20990105T110000Z" in lines
    assert "SUMMARY:Interview (technical 1): Frontend Engineer at Acme Widgets" in lines
    assert not any("old screen" in line for line in lines)
    assert not any("salary" in line for line in lines)
    assert sum(line.startswith("DTSTAMP:") for line in lines) == 2


def test_export_text_output_and_audit(initialised, cli, tmp_path):
    add_app(cli, make_job())
    result = cli("app", "export", "--ics", tmp_path / "cal.ics")
    assert result.code == 0, result.err
    assert "Exported 1 calendar events (1 follow-ups, 0 interviews)" in result.out
    event = [item for item in audit.list_events(20) if item["action"] == "app.export"][0]
    assert event["details"]["format"] == "ics"


def test_export_escapes_untrusted_text(initialised, cli, tmp_path):
    job = make_job(company="Back\\slash; Co, Ltd", title="Dev\nOps\x07Lead")
    add_app(cli, job)
    path = tmp_path / "cal.ics"
    export(cli, path)
    lines = unfold(path.read_bytes())
    assert "SUMMARY:Follow up: Dev\\nOps Lead at Back\\\\slash\\; Co\\, Ltd" in lines
    assert "\x07" not in path.read_text(encoding="utf-8")


def test_export_folds_long_lines_with_crlf(initialised, cli, tmp_path):
    add_app(cli, make_job(title=LONG_TITLE))
    path = tmp_path / "cal.ics"
    export(cli, path)
    raw = path.read_bytes()
    physical = raw.split(b"\r\n")
    assert raw.endswith(b"\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert all(len(line) <= 75 for line in physical)
    assert any(line.startswith(b" ") for line in physical)
    assert f"SUMMARY:Follow up: {LONG_TITLE.strip()} at Acme Widgets" in unfold(raw)


def test_export_skips_closed_statuses(initialised, cli, tmp_path):
    keep = add_app(cli, make_job())
    drop = add_app(cli, make_job(title="Rejected Role"))
    assert cli("app", "update", drop, "--status", "rejected").code == 0
    path = tmp_path / "cal.ics"
    data = export(cli, path)
    lines = unfold(path.read_bytes())
    assert data["follow_ups"] == 1
    assert f"UID:jobwise-followup-{keep}@jobwise.local" in lines
    assert f"UID:jobwise-followup-{drop}@jobwise.local" not in lines


def test_empty_calendar_is_valid(initialised, cli, tmp_path):
    path = tmp_path / "empty.ics"
    data = export(cli, path)
    assert (data["events"], data["follow_ups"], data["interviews"]) == (0, 0, 0)
    lines = unfold(path.read_bytes())
    assert lines[:3] == ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{ics.PRODID}"]
    assert lines[-2:] == ["END:VCALENDAR", ""]
    assert "BEGIN:VEVENT" not in lines


def test_ics_and_csv_are_mutually_exclusive(initialised, cli, tmp_path):
    result = cli("app", "export", "--ics", tmp_path / "a.ics", "--csv", tmp_path / "a.csv")
    assert result.code != 0
    assert "not allowed with argument" in result.err
    assert not (tmp_path / "a.ics").exists()


def test_import_does_not_accept_ics(initialised, cli, tmp_path):
    assert cli("app", "import", "--ics", tmp_path / "a.ics").code != 0


# --------------------------------------------------------------------------- pure helpers


def test_fold_line_never_splits_multibyte_characters():
    line = "SUMMARY:" + "é" * 80
    folded = ics.fold_line(line)
    parts = folded.split("\r\n")
    assert all(len(part.encode("utf-8")) <= 75 for part in parts)
    assert "".join(part[1:] if index else part for index, part in enumerate(parts)) == line


def test_escape_text_handles_specials_and_controls():
    assert ics.escape_text("a,b;c\\d\r\ne\tf") == "a\\,b\\;c\\\\d\\ne f"
    assert ics.escape_text(None) == ""


def test_build_calendar_is_deterministic_for_fixed_now():
    follow_ups = [{"id": 3, "follow_up_date": "2026-12-20", "company": "X", "title": "Y"}]
    interviews = [{"id": 4, "stage": "HR", "scheduled_at": "2026-12-12T10:00:00Z",
                   "company": None, "title": None}]
    text = ics.build_calendar(follow_ups, interviews, NOW)
    assert text == ics.build_calendar(follow_ups, interviews, NOW)
    assert "DTSTAMP:20261211T093000Z\r\n" in text
    assert "SUMMARY:Interview (HR): ? at ?\r\n" in text
    assert follow_ups[0] == {"id": 3, "follow_up_date": "2026-12-20", "company": "X", "title": "Y"}
