"""`leads`: company hiring contacts, cross-run de-duplication, exports and templated outreach."""

from __future__ import annotations

import csv
import json
import shutil
from datetime import datetime, timedelta, timezone

import pytest

from jobwise import db
from jobwise.leads import outreach, validate

ACME = {"company": "Acme Corp", "website": "https://acme.com", "email": "careers@acme.com",
        "source_url": "https://acme.com/careers", "hiring_roles": "Backend Engineer",
        "industry": "Fintech", "size": "200-500", "headquarters": "Bengaluru"}
TEMPLATE = ("Subject: {role} roles at {company}\n"
            "Hello {company} hiring team,\n\nI am {candidate_name} and I would like to apply for {role}.\n\n"
            "{sender_line}\n")


def _record(company: str, email: str, **extra) -> dict:
    domain = email.split("@", 1)[1]
    return {"company": company, "website": f"https://{domain}", "email": email,
            "source_url": f"https://{domain}/careers", **extra}


def _add(cli, tmp_path, records: list, name: str = "records.json", source: str = "test search"):
    path = tmp_path / name
    path.write_text(json.dumps(records), encoding="utf-8")
    result = cli("leads", "add", "--file", str(path), "--source", source, "--json")
    assert result.code == 0, result.out + result.err
    return result.json["data"]


def _template(tmp_path, text: str = TEMPLATE, name: str = "template.md") -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _draft(cli, tmp_path, *extra: str, text: str = TEMPLATE):
    return cli("leads", "draft", "--template", _template(tmp_path, text), "--candidate-name", "Test User",
               "--sender-line", "Test User, Backend Engineer", *extra, "--json")


def _companies(count: int) -> list[dict]:
    return [_record(f"Company {chr(65 + i)}{chr(65 + i)}", f"careers@company{i}.example.com")
            for i in range(count)]


# ------------------------------------------------------------------ migration


def test_v2_workspace_upgrades_without_losing_data(jp_env, tmp_path, monkeypatch):
    only_v2 = tmp_path / "v2-migrations"
    only_v2.mkdir()
    for name in ("001_init.sql", "002_autopilot.sql"):
        shutil.copy(db.MIGRATIONS_DIR / name, only_v2)
    real = db.MIGRATIONS_DIR
    monkeypatch.setattr(db, "MIGRATIONS_DIR", only_v2)
    conn = db.connect(create=True)
    now = db.utc_now()
    job = db.insert("jobs", {"company": "Old Co", "title": "Dev", "first_seen": now, "last_seen": now}, conn=conn)
    batch = db.insert("autopilot_batches", {"status": "done", "created_at": now}, conn=conn)
    conn.commit()
    assert db.schema_version(conn) == 2
    conn.close()
    monkeypatch.setattr(db, "MIGRATIONS_DIR", real)
    conn = db.connect()
    try:
        assert db.schema_version(conn) == db.latest_version() >= 3
        assert {"lead_runs", "lead_companies", "lead_contacts", "lead_batches", "lead_messages"} <= set(
            db.table_names(conn))
        assert db.get("jobs", job, conn=conn)["company"] == "Old Co"
        assert db.get("autopilot_batches", batch, conn=conn)["status"] == "done"
    finally:
        conn.close()


# ----------------------------------------------------------------- validation


@pytest.mark.parametrize("local", [
    "careers", "jobs", "hr", "talent", "talentacquisition", "recruitment", "people", "cv", "joinus",
    "careers.in", "hr-india", "careers_blr", "talent.acquisition", "acmecareers", "careers.acme", "hrteam",
    "india.careers",
])
def test_role_addresses_are_accepted(local):
    assert validate.role_local_part(local, {"acme", "acmecorp"})


@pytest.mark.parametrize("local", [
    "john.doe", "johndoe", "jdoe", "hr.priya", "priya.hr", "jobin", "hrpriya", "info", "contact", "hello",
    "noreply", "careers2024", "careers+x", "careers.in.blr.team", "john", "ceo", "",
])
def test_personal_or_generic_addresses_are_rejected(local):
    assert not validate.role_local_part(local, {"acme", "acmecorp"})


def test_valid_record_is_accepted(initialised, cli, tmp_path):
    data = _add(cli, tmp_path, [ACME])
    assert data["run"]["added"] == 1 and data["records"][0]["outcome"] == "added"
    saved = cli("leads", "list", "--json").json["data"][0]
    assert saved["email"] == "careers@acme.com" and saved["source_url"] == "https://acme.com/careers"
    assert saved["domain"] == "acme.com" and saved["hiring_roles"] == "Backend Engineer"


@pytest.mark.parametrize("change,reason", [
    ({"email": "john.doe@acme.com"}, "not a hiring role address"),
    ({"email": "careers@gmail.com"}, "free-mail"),
    ({"email": "careers@yahoo.co.in"}, "free-mail"),
    ({"email": "careers@other.com"}, "not on the company's domain acme.com"),
    ({"source_url": ""}, "source_url is missing"),
    ({"source_url": "https://www.linkedin.com/company/acme"}, "source_url must be on acme.com"),
    ({"source_url": "https://boards.greenhouse.io/othercompany"}, "source_url must be on acme.com"),
    ({"website": "https://gmail.com"}, "free-mail provider"),
    ({"website": "https://acme.vercel.app"}, "not the company's own website"),
    ({"phone": "+1 555 0100"}, "personal data field(s) phone"),
    ({"contact_name": "John Doe"}, "personal data field(s) contact_name"),
    ({"notes": "call +1 555 010 0199"}, "phone number"),
    ({"notes": "or write to john.doe@acme.com"}, "email address"),
    ({"company": ""}, "company name is missing"),
])
def test_invalid_records_are_rejected(initialised, cli, tmp_path, change, reason):
    data = _add(cli, tmp_path, [{**ACME, **change}])
    outcome = data["records"][0]
    assert outcome["outcome"] == "rejected" and reason in outcome["reason"]
    assert data["run"]["added"] == 0 and cli("leads", "list", "--json").json["data"] == []


def test_ats_page_for_the_company_and_subdomains_are_accepted(initialised, cli, tmp_path):
    records = [
        {**ACME, "email": "Careers.IN@acme.com", "source_url": "https://boards.greenhouse.io/acmecorp"},
        {**ACME, "email": "jobs@careers.acme.com", "source_url": "https://acme.wd5.myworkdayjobs.com/en-US/ext"},
        {"company": "Gamma Pvt Ltd", "website": "www.gamma.co.in", "email": "hr@gamma.co.in",
         "source_url": "https://jobs.lever.co/gamma"},
    ]
    data = _add(cli, tmp_path, records)
    assert [r["outcome"] for r in data["records"]] == ["added", "added", "added"]
    assert data["records"][0]["email"] == "careers.in@acme.com"  # stored lower-case


def test_csv_input_is_accepted(initialised, cli, tmp_path):
    path = tmp_path / "records.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ACME))
        writer.writeheader()
        writer.writerow(ACME)
    result = cli("leads", "add", "--file", str(path), "--json")
    assert result.code == 0 and result.json["data"]["run"]["added"] == 1


def test_bad_input_files_are_refused(initialised, cli, tmp_path):
    assert cli("leads", "add", "--file", str(tmp_path / "missing.json"), "--json").code == 1
    bad = tmp_path / "bad.json"
    bad.write_text('{"nope": 1}', encoding="utf-8")
    assert cli("leads", "add", "--file", str(bad), "--json").code == 2


# ------------------------------------------------------------------ de-duplication


def test_second_run_adds_nothing_and_names_the_earlier_run(initialised, cli, tmp_path):
    records = [ACME, _record("Beta Labs", "jobs@beta.example.com")]
    first = _add(cli, tmp_path, records)
    assert first["run"]["added"] == 2
    second = _add(cli, tmp_path, records + [{**ACME, "email": "CAREERS@ACME.COM"}])
    assert second["run"]["added"] == 0 and second["run"]["duplicates"] == 3
    for outcome in second["records"]:
        assert outcome["outcome"] == "duplicate"
        assert outcome["run_id"] == first["run"]["id"] and outcome["run_date"]
    runs = cli("leads", "runs", "--json").json["data"]
    assert [r["id"] for r in runs] == [second["run"]["id"], first["run"]["id"]]
    assert runs[0]["received"] == 3 and runs[0]["source"] == "test search"
    assert len(cli("leads", "list", "--json").json["data"]) == 2


def test_repeat_inside_one_file_is_a_duplicate(initialised, cli, tmp_path):
    data = _add(cli, tmp_path, [ACME, ACME])
    assert [r["outcome"] for r in data["records"]] == ["added", "duplicate"]
    assert data["records"][1]["reason"] == "repeated in this file"


def test_new_address_for_known_company_reuses_it_and_fills_blanks(initialised, cli, tmp_path):
    _add(cli, tmp_path, [{**ACME, "industry": ""}])
    _add(cli, tmp_path, [{**ACME, "email": "jobs@acme.com", "industry": "Payments", "hiring_roles": "Other"}])
    rows = cli("leads", "list", "--json").json["data"]
    assert len(rows) == 2 and rows[0]["company_id"] == rows[1]["company_id"]
    assert rows[1]["industry"] == "Payments" and rows[1]["hiring_roles"] == "Backend Engineer"


# ----------------------------------------------------------------------- export


def test_export_writes_only_the_latest_runs_new_records(initialised, cli, tmp_path, jp_env):
    _add(cli, tmp_path, [ACME])
    second = _add(cli, tmp_path, [ACME, _record("Beta Labs", "jobs@beta.example.com", notes="=HYPERLINK(1)")])
    result = cli("leads", "export", "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["rows"] == 1 and data["run_id"] == second["run"]["id"]
    assert data["path"].startswith(str(jp_env.workspace / "exports"))
    with open(data["path"], encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["email"] for row in rows] == ["jobs@beta.example.com"]
    assert rows[0]["notes"] == "'=HYPERLINK(1)"  # formula from a web page is neutralised
    first = cli("leads", "export", "--run", "1", "--json").json["data"]
    assert first["rows"] == 1 and first["path"].endswith("leads-run-1.csv")


def test_export_since_and_xlsx(initialised, cli, tmp_path):
    pytest.importorskip("openpyxl")
    _add(cli, tmp_path, [ACME, _record("Beta Labs", "jobs@beta.example.com")])
    today = datetime.now().date().isoformat()
    data = cli("leads", "export", "--since", today, "--format", "xlsx", "--json").json["data"]
    assert data["rows"] == 2 and data["path"].endswith(".xlsx")
    from openpyxl import load_workbook
    sheet = load_workbook(data["path"]).active
    assert sheet.cell(1, 4).value == "email" and sheet.max_row == 3
    future = cli("leads", "export", "--since", "2999-01-01", "--json").json["data"]
    assert future["rows"] == 0 and future["path"] is None


def test_export_with_no_new_records_writes_nothing(initialised, cli, tmp_path):
    _add(cli, tmp_path, [ACME])
    _add(cli, tmp_path, [ACME])
    data = cli("leads", "export", "--json").json["data"]
    assert data["rows"] == 0 and data["path"] is None
    assert cli("leads", "export", "--run", "99", "--json").code == 2


# ------------------------------------------------------------------------ draft


def test_draft_personalises_each_message_and_appends_opt_out(initialised, cli, tmp_path):
    _add(cli, tmp_path, _companies(3))
    result = _draft(cli, tmp_path, "--role", "Backend Engineer")
    assert result.code == 0, result.out
    messages = result.json["data"]["messages"]
    assert len(messages) == 3 and len({m["body"] for m in messages}) == 3
    for message in messages:
        assert message["company"] in message["body"] and message["company"] in message["subject"]
        assert message["body"].endswith(outreach.OPT_OUT_LINE)
        assert "Test User" in message["body"] and message["status"] == "drafted"
    assert "Jobwise never sends" in cli("leads", "batch").out


def test_draft_respects_limit_and_one_address_per_company(initialised, cli, tmp_path):
    _add(cli, tmp_path, [ACME, {**ACME, "email": "jobs@acme.com"}, *_companies(3)])
    first = _draft(cli, tmp_path, "--limit", "2").json["data"]["messages"]
    assert len(first) == 2
    second = _draft(cli, tmp_path).json["data"]["messages"]
    companies = [m["company"] for m in first + second]
    assert len(companies) == len(set(companies)) == 4  # acme only once: it has a pending draft
    assert cli("leads", "draft", "--template", _template(tmp_path), "--limit", "51", "--json").code == 1


def test_daily_cap_counts_every_batch_of_the_day(initialised, cli, tmp_path):
    _add(cli, tmp_path, _companies(3))
    conn = db.connect()
    try:
        today = datetime.now().date().isoformat()
        batch = db.insert("lead_batches", {"created_at": db.utc_now(), "local_date": today}, conn=conn)
        contact = db.query("SELECT id FROM lead_contacts ORDER BY id DESC LIMIT 1", conn=conn)[0]["id"]
        for index in range(outreach.MAX_PER_DAY - 1):
            db.insert("lead_messages", {"batch_id": batch, "contact_id": contact, "to_email": "x",
                                        "subject": "s", "body": f"b{index}", "status": "skipped"
                                        if index == 0 else "sent", "sent_at": "2000-01-01T00:00:00Z"},
                      conn=conn)
        conn.commit()
    finally:
        conn.close()
    data = _draft(cli, tmp_path).json["data"]  # 48 counted (skipped ones do not count): 2 left
    assert len(data["messages"]) == 2 and data["cap"]["used"] == outreach.MAX_PER_DAY
    full = _draft(cli, tmp_path)
    assert full.code == 2 and "cap" in full.json["error"]


def test_suppressed_and_recently_emailed_contacts_are_never_picked(initialised, cli, tmp_path):
    _add(cli, tmp_path, [ACME, {**ACME, "email": "jobs@acme.com"},
                         _record("Beta Labs", "jobs@beta.example.com"),
                         _record("Gamma Co", "careers@gamma.example.com"),
                         {**_record("Gamma Co", "hr@gamma.example.com")}])
    assert cli("leads", "optout", "careers@acme.com", "--json").code == 0  # whole company
    assert cli("leads", "bounced", "3", "--json").code == 0  # beta only address
    first = _draft(cli, tmp_path).json["data"]["messages"]
    assert [m["to"] for m in first] == ["careers@gamma.example.com"]
    assert cli("leads", "sent", str(first[0]["id"]), "--json").code == 0
    again = _draft(cli, tmp_path)
    assert again.code == 0 and again.json["data"]["messages"] == []  # gamma emailed < 90 days ago
    conn = db.connect()
    try:
        old = (datetime.now(timezone.utc) - timedelta(days=outreach.COOLDOWN_DAYS + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute("UPDATE lead_messages SET sent_at = ?", (old,))
        conn.commit()
    finally:
        conn.close()
    later = _draft(cli, tmp_path).json["data"]["messages"]
    assert [m["to"] for m in later] == ["hr@gamma.example.com"]  # never the same address twice


@pytest.mark.parametrize("text,error", [
    ("Subject: Hi\nHello hiring team, I would like to apply.", "must use {company}"),
    ("Subject: {company}\nHello team, I would like to apply.", "must use {company}"),
    ("Hello {company}, I am {name}.", "unknown placeholder(s) {name}"),
    ("Hello {company}, {company.__class__}", "unknown placeholder"),
    ("Subject: only a subject", "no body"),
])
def test_bad_templates_are_refused(initialised, cli, tmp_path, text, error):
    _add(cli, tmp_path, [ACME])
    result = _draft(cli, tmp_path, text=text)
    assert result.code == 2 and error in result.json["error"]


def test_candidate_name_must_be_given_or_confirmed(initialised, cli, tmp_path):
    _add(cli, tmp_path, [ACME])
    result = cli("leads", "draft", "--template", _template(tmp_path), "--json")
    assert result.code == 2 and "--candidate-name" in result.json["error"]


def test_no_eligible_contacts_creates_no_batch(initialised, cli, tmp_path):
    result = _draft(cli, tmp_path)
    assert result.code == 0 and result.json["data"]["batch"] is None
    assert cli("leads", "batch", "--json").code == 2


# ------------------------------------------------------------- sent and suppress


def test_sent_skip_and_batch_status(initialised, cli, tmp_path):
    _add(cli, tmp_path, _companies(2))
    messages = _draft(cli, tmp_path).json["data"]["messages"]
    first, second = (m["id"] for m in messages)
    assert cli("leads", "sent", "999", "--json").code == 2
    sent = cli("leads", "sent", str(first), "--json")
    assert sent.code == 0 and sent.json["data"][0]["changed"] is True
    assert cli("leads", "sent", str(first), "--json").json["data"][0]["changed"] is False
    assert cli("leads", "skip", str(first), "--json").code == 2  # already sent
    assert cli("leads", "skip", str(second), "--reason", "changed my mind", "--json").code == 0
    batch = cli("leads", "batch", "--json").json["data"]
    assert batch["batch"]["status"] == "done"
    statuses = {m["id"]: (m["status"], m["sent_at"]) for m in batch["messages"]}
    assert statuses[first][0] == "sent" and statuses[first][1]
    assert statuses[second] == ("skipped", None)


def test_optout_skips_pending_drafts_of_the_company(initialised, cli, tmp_path):
    _add(cli, tmp_path, [ACME, {**ACME, "email": "jobs@acme.com"}])
    message = _draft(cli, tmp_path).json["data"]["messages"][0]
    result = cli("leads", "optout", "jobs@acme.com", "--json")
    assert result.code == 0 and result.json["data"]["skipped_drafts"] == 1
    batch = cli("leads", "batch", "--json").json["data"]
    assert batch["messages"][0]["id"] == message["id"] and batch["messages"][0]["status"] == "skipped"
    assert _draft(cli, tmp_path).json["data"]["messages"] == []
    assert cli("leads", "bounced", "jobs@acme.com", "--json").json["data"]["status"] == "opted_out"
    assert cli("leads", "optout", "nobody@acme.com", "--json").code == 2
    listed = cli("leads", "list", "--status", "opted_out", "--json").json["data"]
    assert [row["email"] for row in listed] == ["jobs@acme.com"]


def test_every_write_is_audited(initialised, cli, tmp_path):
    _add(cli, tmp_path, [ACME])
    _draft(cli, tmp_path)
    cli("leads", "optout", "1")
    actions = {event["action"] for event in cli("audit", "list", "--json").json["data"]}
    assert {"leads.add", "leads.draft", "leads.opted_out"} <= actions
