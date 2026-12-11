"""`contact` group (package E): add, list, log-outreach, update-outreach.

All names, companies and messages are fictional.
"""

from __future__ import annotations

import json

import pytest

from jobpilot import db

MESSAGE = (
    "Hi Mira, I saw the Platform Engineer opening at Examplecorp. I led the move of our "
    "billing service to Kubernetes at Fictive Labs. Would you be open to referring me?"
)


def _add(cli, *extra: str) -> dict:
    result = cli("contact", "add", "--json", *extra)
    assert result.code == 0, result.out + result.err
    return result.json["data"]


def _job(company: str = "Examplecorp", title: str = "Platform Engineer") -> int:
    now = db.utc_now()
    return db.insert("jobs", {"company": company, "title": title, "first_seen": now, "last_seen": now})


def _log(cli, contact_id: int, *extra: str, message: str = MESSAGE, channel: str = "email"):
    args = ["contact", "log-outreach", "--contact", str(contact_id), "--kind", "referral",
            "--channel", channel, "--message-file", "-", "--json", *extra]
    return cli(*args, stdin=message)


def _audit_actions(cli) -> list[str]:
    return [event["action"] for event in cli("audit", "list", "--json").json["data"]]


@pytest.fixture
def contact_id(initialised, cli) -> int:
    data = _add(cli, "--name", "Mira Example", "--company", "Examplecorp", "--role",
                "Engineering Manager", "--channel", "linkedin", "--profile-url",
                "https://www.linkedin.com/in/mira-example", "--notes", "Spoke at FictionConf")
    return data["id"]


# ----------------------------------------------------------------------------- add


def test_add_stores_fields_and_audits(initialised, cli, contact_id):
    row = db.get("contacts", contact_id)
    assert row["name"] == "Mira Example" and row["company"] == "Examplecorp"
    assert row["role"] == "Engineering Manager" and row["channel"] == "linkedin"
    assert row["profile_url"].startswith("https://") and row["created_at"]
    assert "contact.add" in _audit_actions(cli)


def test_add_duplicate_returns_existing_without_write(initialised, cli, contact_id):
    before = len(_audit_actions(cli))
    data = _add(cli, "--name", "mira example", "--company", "EXAMPLECORP")
    assert data == {"id": contact_id, "created": False}
    assert len(_audit_actions(cli)) == before
    assert len(db.query("SELECT id FROM contacts")) == 1


def test_add_human_output(initialised, cli):
    result = cli("contact", "add", "--name", "Ravi Sample")
    assert result.code == 0 and "Added contact 1." in result.out


@pytest.mark.parametrize(
    "extra",
    [
        ["--notes", "personal mail ravi.sample@gmail.com"],
        ["--notes", "call +91 98765 43210 after 6"],
        ["--role", "Recruiter (ravi@yahoo.co.in)"],
        ["--profile-url", "linkedin.com/in/ravi"],
        ["--profile-url", "javascript:alert(1)"],
    ],
)
def test_add_rejects_private_data_and_bad_urls(initialised, cli, extra):
    result = cli("contact", "add", "--name", "Ravi Sample", "--json", *extra)
    assert result.code == 2 and result.json["ok"] is False
    assert db.query("SELECT id FROM contacts") == []


def test_add_allows_work_email_and_dates(initialised, cli):
    data = _add(cli, "--name", "Ravi Sample", "--notes",
                "Work email ravi@examplecorp.test; met 2026-11-20")
    assert data["created"] is True


@pytest.mark.parametrize("extra", [["--name", "   "], ["--name", "X", "--channel", "whatsapp"], []])
def test_add_usage_and_validation_errors(initialised, cli, extra):
    assert cli("contact", "add", *extra).code in (1, 2)


def test_add_requires_init(jp_env, cli):
    assert cli("contact", "add", "--name", "Ravi Sample").code == 4


# ----------------------------------------------------------------------------- list


def test_list_includes_outreach_history(initialised, cli, contact_id):
    assert _log(cli, contact_id).code == 0
    contacts = cli("contact", "list", "--json").json["data"]
    assert [c["id"] for c in contacts] == [contact_id]
    assert contacts[0]["outreach"][0]["status"] == "draft"
    assert "last: referral draft" in cli("contact", "list").out


def test_list_company_filter_is_case_insensitive_substring(initialised, cli, contact_id):
    _add(cli, "--name", "Ravi Sample", "--company", "Other Co")
    names = [c["name"] for c in cli("contact", "list", "--company", "examplec", "--json").json["data"]]
    assert names == ["Mira Example"]
    assert cli("contact", "list", "--company", "100%", "--json").json["data"] == []


def test_list_job_filter_matches_outreach_or_company(initialised, cli, contact_id):
    other = _add(cli, "--name", "Ravi Sample", "--company", "Other Co")["id"]
    _add(cli, "--name", "Lena Placeholder", "--company", "Third Co")
    job_id = _job()
    assert _log(cli, other, "--job", str(job_id), message="Hi Ravi, quick question about the role.").code == 0
    ids = {c["id"] for c in cli("contact", "list", "--job", str(job_id), "--json").json["data"]}
    assert ids == {contact_id, other}


def test_list_unknown_job_and_empty(initialised, cli):
    assert cli("contact", "list", "--job", "99").code == 2
    assert cli("contact", "list").out.strip() == "No contacts found."


# ----------------------------------------------------------------------------- log-outreach


def test_log_outreach_draft_from_stdin(initialised, cli, contact_id):
    job_id = _job()
    result = _log(cli, contact_id, "--job", str(job_id))
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["status"] == "draft" and data["chars"] == len(MESSAGE)
    row = db.get("outreach", data["id"])
    assert row["message"] == MESSAGE and row["sent_at"] is None and row["job_id"] == job_id
    assert "outreach.log" in _audit_actions(cli)


def test_log_outreach_from_file_as_sent(initialised, cli, contact_id, tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("Thanks for your time today, Mira.", encoding="utf-8")
    result = cli("contact", "log-outreach", "--contact", str(contact_id), "--kind", "thanks",
                 "--channel", "email", "--message-file", str(path), "--status", "sent", "--json")
    assert result.code == 0, result.out
    assert db.get("outreach", result.json["data"]["id"])["sent_at"]


def test_log_outreach_enforces_linkedin_note_limit(initialised, cli, contact_id):
    assert _log(cli, contact_id, channel="linkedin_note", message="x" * 301).code == 2
    assert _log(cli, contact_id, channel="linkedin_note", message="x" * 300).code == 0


def test_log_outreach_blocks_same_message_to_another_contact(initialised, cli, contact_id):
    other = _add(cli, "--name", "Ravi Sample", "--company", "Examplecorp")["id"]
    assert _log(cli, contact_id).code == 0
    assert _log(cli, contact_id).code == 0  # re-logging for the same person is fine
    result = _log(cli, other)
    assert result.code == 2 and "mass messaging" in result.json["error"]


@pytest.mark.parametrize(
    "contact, extra, message, code",
    [
        ("99", [], MESSAGE, 2),
        (None, ["--job", "99"], MESSAGE, 2),
        (None, [], "   ", 2),
        (None, ["--status", "replied"], MESSAGE, 1),
    ],
)
def test_log_outreach_errors(initialised, cli, contact_id, contact, extra, message, code):
    result = _log(cli, int(contact or contact_id), *extra, message=message)
    assert result.code == code
    assert db.query("SELECT id FROM outreach") == []


def test_log_outreach_missing_file(initialised, cli, contact_id, tmp_path):
    result = cli("contact", "log-outreach", "--contact", str(contact_id), "--kind", "referral",
                 "--channel", "email", "--message-file", str(tmp_path / "nope.txt"))
    assert result.code == 1


# ----------------------------------------------------------------------------- update-outreach


def _draft(cli, contact_id) -> int:
    return _log(cli, contact_id).json["data"]["id"]


def test_update_outreach_lifecycle(initialised, cli, contact_id):
    outreach_id = _draft(cli, contact_id)
    sent = cli("contact", "update-outreach", str(outreach_id), "--status", "sent", "--json")
    assert sent.code == 0 and sent.json["data"]["status"] == "sent"
    sent_at = db.get("outreach", outreach_id)["sent_at"]
    assert sent_at
    replied = cli("contact", "update-outreach", str(outreach_id), "--status", "replied",
                  "--response", "Happy to refer you; send your resume.", "--json")
    assert replied.code == 0
    row = db.get("outreach", outreach_id)
    assert row["status"] == "replied" and row["response"].startswith("Happy")
    assert row["sent_at"] == sent_at
    assert _audit_actions(cli).count("outreach.update") == 2


def test_update_outreach_no_reply_then_late_reply_from_stdin(initialised, cli, contact_id):
    outreach_id = _draft(cli, contact_id)
    for status in ("sent", "no_reply"):
        assert cli("contact", "update-outreach", str(outreach_id), "--status", status).code == 0
    result = cli("contact", "update-outreach", str(outreach_id), "--status", "replied",
                 "--response-file", "-", stdin="Sorry for the delay!")
    assert result.code == 0
    assert db.get("outreach", outreach_id)["response"] == "Sorry for the delay!"


@pytest.mark.parametrize(
    "extra, code",
    [
        (["--status", "replied"], 2),          # draft cannot jump to replied
        (["--status", "no_reply"], 2),
        (["--response", "hello"], 2),          # response needs status replied
        ([], 1),                               # nothing to update
        (["--status", "draft"], 1),            # not an allowed choice
        (["--response", "a", "--response-file", "-"], 1),
    ],
)
def test_update_outreach_rejects_bad_changes(initialised, cli, contact_id, extra, code):
    outreach_id = _draft(cli, contact_id)
    assert cli("contact", "update-outreach", str(outreach_id), *extra).code == code
    assert db.get("outreach", outreach_id)["status"] == "draft"


def test_update_outreach_unknown_id(initialised, cli):
    assert cli("contact", "update-outreach", "42", "--status", "sent").code == 2


def test_audit_details_have_no_message_text(initialised, cli, contact_id):
    _draft(cli, contact_id)
    events = cli("audit", "list", "--json").json["data"]
    assert MESSAGE not in json.dumps(events)
