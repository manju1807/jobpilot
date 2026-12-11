"""Tracker export and import: xlsx layout, round trips, aliases, locked files (package D)."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from jobpilot import db
from jobpilot.tracker import atomic, csv_io, layout, xlsx

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SAMPLE = FIXTURES / "tracker-sample.xlsx"

JOBS = (
    {"source": "naukri", "source_job_id": "300101", "company": "Acme Widgets",
     "title": "Frontend Engineer", "location": "Pune", "exp_min": 3, "exp_max": 5,
     "salary_text": "12-18 LPA", "url": "https://www.naukri.com/job-listings-acme-300101"},
    {"source": "linkedin", "company": "Globex Labs", "title": "React Developer",
     "location": "Bengaluru", "exp_min": 2, "exp_max": None,
     "url": "https://www.linkedin.com/jobs/view/4000000001"},
    {"source": "manual", "company": "Umbrella Analytics", "title": "Software Engineer II",
     "location": "Hyderabad", "exp_min": 4, "exp_max": 4},
    {"source": "greenhouse", "company": "Initech Systems", "title": "UI Engineer",
     "url": "https://boards.greenhouse.io/initech/jobs/5550001"},
)
APPS = (
    ("1", "naukri", "applied", "2026-03-02", "Recruiter viewed profile"),
    ("2", "linkedin", "interview", "2026-03-04", "Round 1, Friday"),
    ("3", "company_site", "rejected", "2026-03-05", None),
    ("4", "ats", "to_apply", None, None),
)


def seed(cli) -> None:
    now = db.utc_now()
    for job in JOBS:
        db.insert("jobs", {**job, "status": "new", "first_seen": now, "last_seen": now})
    for job_id, channel, status, when, notes in APPS:
        args = ["app", "add", "--job", job_id, "--channel", channel, "--status", status]
        args += ["--date", when] if when else []
        args += ["--notes", notes] if notes else []
        assert cli(*args).code == 0


def fresh_workspace(cli, root: Path) -> str:
    workspace = str(root / "second")
    assert cli("--workspace", workspace, "init").code == 0
    return workspace


def table_counts(workspace: str | None = None) -> tuple[int, int]:
    conn = db.connect(workspace)
    try:
        return tuple(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("jobs", "applications"))
    finally:
        conn.close()


def strip_row_numbers(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in row.items() if k != "_row"} for row in rows]


# --------------------------------------------------------------------------- xlsx


def test_xlsx_round_trip(initialised, cli, tmp_path):
    pytest.importorskip("openpyxl")
    seed(cli)
    first = tmp_path / "first.xlsx"
    assert cli("app", "export", "--xlsx", first).code == 0
    exported = strip_row_numbers(xlsx.read_tracker(first))
    assert len(exported) == 4
    assert exported[0]["exp_asked"] == "3-5" and exported[0]["job_id"] == "300101"
    assert exported[-1]["status"] == "To apply" and exported[-1]["date_applied"] is None

    workspace = fresh_workspace(cli, tmp_path)
    result = cli("--workspace", workspace, "app", "import", "--xlsx", first, "--json")
    assert result.code == 0, result.out
    assert (result.json["data"]["created"], result.json["data"]["skipped"]) == (4, 0)
    second = tmp_path / "second.xlsx"
    assert cli("--workspace", workspace, "app", "export", "--xlsx", second).code == 0
    assert strip_row_numbers(xlsx.read_tracker(second)) == exported


def test_xlsx_layout(initialised, cli, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    seed(cli)
    target = tmp_path / "tracker.xlsx"
    cli("app", "export", "--xlsx", target)
    book = openpyxl.load_workbook(target)
    assert book.sheetnames == ["Tracker", "Summary"]
    sheet = book["Tracker"]
    assert tuple(cell.value for cell in sheet[1]) == layout.HEADERS
    assert sheet.freeze_panes == "A2"
    end = 1 + 4 + xlsx.SPARE_ROWS
    assert sheet.auto_filter.ref == f"A1:M{end}"
    assert sheet["A1"].font.name == "Arial" and sheet["A1"].font.bold
    assert sheet["C2"].font.name == "Arial" and sheet[f"C{end}"].font.name == "Arial"
    validation = sheet.data_validations.dataValidation[0]
    assert str(validation.sqref) == f"I2:I{end}"
    assert validation.formula1 == '"To apply,Applied,Viewed,Shortlisted,Interview,Offer,Rejected,Withdrawn"'
    ranges = {str(item.sqref): item.rules for item in sheet.conditional_formatting}
    assert len(ranges[f"I2:I{end}"]) == 8
    due_rule = ranges[f"J2:J{end}"][0]
    assert "TODAY()" in due_rule.formula[0] and '"Applied"' in due_rule.formula[0]
    assert sheet["B2"].number_format == "yyyy-mm-dd"


def test_summary_formulas(initialised, cli, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    seed(cli)
    target = tmp_path / "tracker.xlsx"
    cli("app", "export", "--xlsx", target)
    summary = openpyxl.load_workbook(target)["Summary"]
    cells = {summary.cell(row=r, column=1).value: summary.cell(row=r, column=2).value
             for r in range(1, summary.max_row + 1)}
    rng = "Tracker!$I$2:$I$205"
    assert cells["Applied"] == f'=COUNTIF({rng},"Applied")'
    assert cells["To apply"] == f'=COUNTIF({rng},"To apply")'
    assert cells["Total tracked"] == f"=COUNTA({rng})"
    assert cells["Applications sent"] == f'=B12-COUNTIF({rng},"To apply")'
    assert summary["A12"].value == "Total tracked" and summary["A13"].value == "Applications sent"
    assert cells["Response rate"] == "=IFERROR((B6+B7+B8+B9)/B13,0)"
    assert [summary[f"A{row}"].value for row in (6, 7, 8, 9)] == ["Shortlisted", "Interview", "Offer", "Rejected"]
    due = cells["Follow-ups due"]
    assert due.startswith("=COUNTIFS(Tracker!$J$2:$J$205,\"<=\"&TODAY()," + rng + ',"Applied")')
    assert '"Viewed"' in due
    legend = [summary.cell(row=r, column=1).value or "" for r in range(1, summary.max_row + 1)]
    assert any("re-import" in line for line in legend)


def test_locked_file_falls_back(initialised, cli, tmp_path, monkeypatch):
    pytest.importorskip("openpyxl")
    seed(cli)
    target = tmp_path / "tracker.xlsx"
    real_replace = os.replace

    def locked_replace(src, dst):
        if Path(dst) == target.resolve():
            raise PermissionError(13, "Permission denied", str(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(atomic.os, "replace", locked_replace)
    result = cli("app", "export", "--xlsx", target, "--json")
    assert result.code == 5
    payload = result.json
    saved = Path(payload["data"]["path"])
    assert re.fullmatch(r"tracker \(updated \d{8}-\d{4}\)\.xlsx", saved.name)
    assert saved.exists() and not target.exists()
    assert str(saved) in payload["error"]
    assert len(xlsx.read_tracker(saved)) == 4
    assert not list(tmp_path.glob(".~*"))  # temp files cleaned up
    event = db.query("SELECT result FROM audit_events WHERE action = 'app.export'")[0]
    assert event["result"] == "locked"


def test_header_aliases_and_sample_tracker(initialised, cli):
    pytest.importorskip("openpyxl")
    result = cli("app", "import", "--xlsx", SAMPLE, "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert (data["created"], data["updated"], data["skipped"]) == (4, 0, 2)
    reasons = {item["row"]: item["reason"] for item in data["skipped_rows"]}
    assert "no Company, Link or Job ID" in reasons[8] and "Ghosted" in reasons[9]
    rows = db.query(
        "SELECT j.company, j.source, j.source_job_id, j.exp_min, j.exp_max, a.status, "
        "a.date_applied, a.channel, a.notes FROM applications a JOIN jobs j ON j.id = a.job_id ORDER BY a.id"
    )
    acme, globex, initech, umbrella = rows
    assert acme["source_job_id"] == "300101" and acme["notes"] == "Recruiter viewed profile"
    assert acme["source"] == "naukri" and (acme["exp_min"], acme["exp_max"]) == (3, 5)
    assert globex["date_applied"] == "2026-11-05" and globex["source"] == "linkedin"
    assert initech["status"] == "to_apply" and initech["date_applied"] is None
    assert initech["source"] == "greenhouse" and initech["exp_max"] is None
    assert umbrella["channel"] == "company_site" and umbrella["source"] == "manual"


def test_import_is_idempotent(initialised, cli):
    pytest.importorskip("openpyxl")
    cli("app", "import", "--xlsx", SAMPLE)
    counts = table_counts()
    again = cli("app", "import", "--xlsx", SAMPLE, "--json").json["data"]
    assert (again["created"], again["updated"], again["unchanged"]) == (0, 0, 4)
    assert table_counts() == counts


def test_import_updates_changed_rows(initialised, cli, tmp_path):
    pytest.importorskip("openpyxl")
    seed(cli)
    target = tmp_path / "tracker.csv"
    cli("app", "export", "--csv", target)
    text = target.read_text(encoding="utf-8-sig").replace("Applied,2026-03-09", "Viewed,2026-03-09")
    target.write_text(text, encoding="utf-8-sig")
    data = cli("app", "import", "--csv", target, "--json").json["data"]
    assert (data["created"], data["updated"], data["unchanged"]) == (0, 1, 3)
    assert db.get("applications", 1)["status"] == "viewed"
    assert table_counts() == (4, 4)


def test_import_matches_existing_job_by_link(initialised, cli, tmp_path):
    seed(cli)
    target = tmp_path / "manual.csv"
    target.write_text(
        "Company,Role,Status,Link\n"
        "Globex Labs (typo),React Dev,Offer,https://www.linkedin.com/jobs/view/4000000001/\n",
        encoding="utf-8",
    )
    data = cli("app", "import", "--csv", target, "--json").json["data"]
    assert (data["created"], data["updated"]) == (0, 1)
    assert db.get("applications", 2)["status"] == "offer"


def test_import_errors(initialised, cli, tmp_path):
    assert cli("app", "import", "--csv", tmp_path / "missing.csv").code == 1  # missing file: usage
    bad = tmp_path / "bad.csv"
    bad.write_text("Name,Phone\nA,B\n", encoding="utf-8")
    assert cli("app", "import", "--csv", bad).code == 2
    assert cli("app", "import").code == 1


# --------------------------------------------------------------------------- csv


def test_csv_round_trip(initialised, cli, tmp_path):
    seed(cli)
    first = tmp_path / "first.csv"
    assert cli("app", "export", "--csv", first).code == 0
    raw = first.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8-sig").splitlines()[0] == ",".join(layout.HEADERS)
    workspace = fresh_workspace(cli, tmp_path)
    assert cli("--workspace", workspace, "app", "import", "--csv", first).code == 0
    second = tmp_path / "second.csv"
    cli("--workspace", workspace, "app", "export", "--csv", second)
    assert second.read_bytes() == raw
    assert strip_row_numbers(csv_io.read_tracker(second))[1]["notes"] == "Round 1, Friday"


# --------------------------------------------------------------------------- helpers


@pytest.mark.parametrize(
    "text, expected",
    [("3-5", (3, 5)), ("2 to 4 yrs", (2, 4)), ("5+", (5, None)), ("4", (4, 4)), ("", (None, None))],
)
def test_parse_exp(text, expected):
    assert layout.parse_exp(text) == expected
    if expected[0] is not None:
        assert layout.parse_exp(layout.format_exp(*expected)) == expected


@pytest.mark.parametrize(
    "header, key",
    [("Naukri Job ID", "job_id"), ("Response/Notes", "notes"), ("Response / Notes", "notes"),
     ("  follow-up   date ", "follow_up_date"), ("Exp Asked (yrs)", "exp_asked"), ("Whatever", None)],
)
def test_header_keys(header, key):
    assert layout.header_key(header) == key


def test_source_detection():
    assert layout.source_for("Naukri", None) == "naukri"
    assert layout.source_for("Company site", "https://jobs.lever.co/acme/1") == "lever"
    assert layout.source_for(None, "https://acme.wd1.myworkdayjobs.com/x") == "workday"
    assert layout.source_for("Email", "https://example.org/careers") == "manual"


def test_import_reads_hyperlink_targets_behind_display_text(initialised, cli, tmp_path):
    """Regression: a tracker whose Link cells show "Open job" over the real URL.

    Every row used to get the URL "Open job", so all rows matched the first job.
    """
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Tracker"
    sheet.append(["#", "Date Applied", "Company", "Role", "Apply Via", "Status", "Naukri Job ID", "Link"])
    rows = [("Northwind", "React Developer", "111111"), ("Contoso", "Frontend Engineer", "222222"),
            ("Fabrikam", "UI Engineer", "333333")]
    for number, (company, role, job_id) in enumerate(rows, start=1):
        sheet.append([number, "2026-12-01", company, role, "Naukri", "Applied", job_id, "Open job"])
        cell = sheet.cell(row=number + 1, column=8)
        cell.hyperlink = f"https://jobs.example.test/{job_id}"
    sheet.cell(row=2, column=3).hyperlink = "https://northwind.example.test"  # not the link column
    path = tmp_path / "tracker.xlsx"
    book.save(path)

    result = cli("app", "import", "--xlsx", str(path), "--json")
    assert result.code == 0, result.out + result.err
    jobs = db.query("SELECT company, url, source_job_id FROM jobs ORDER BY id")
    assert [j["company"] for j in jobs] == ["Northwind", "Contoso", "Fabrikam"]
    assert [j["url"] for j in jobs] == [f"https://jobs.example.test/{r[2]}" for r in rows]
    assert len(db.query("SELECT id FROM applications")) == 3


def test_import_ignores_link_text_that_is_not_a_url(initialised, cli, tmp_path):
    path = tmp_path / "plain.csv"
    path.write_text("Company,Role,Apply Via,Status,Link\nNorthwind,React Developer,Naukri,To apply,Open job\n"
                    "Contoso,Frontend Engineer,Naukri,To apply,Open job\n", encoding="utf-8")
    assert cli("app", "import", "--csv", str(path)).code == 0
    jobs = db.query("SELECT company, url FROM jobs ORDER BY id")
    assert [(j["company"], j["url"]) for j in jobs] == [("Northwind", None), ("Contoso", None)]
