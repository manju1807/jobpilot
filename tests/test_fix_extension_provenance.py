"""M11: extension imports are resume_extracted until the user confirms them with --confirm."""

from __future__ import annotations

from conftest import REPO_ROOT
from jobpilot import db

BACKUP = REPO_ROOT / "tests" / "fixtures" / "extension_backup_v2.json"


def facts(cli) -> dict:
    rows = cli("profile", "show", "--json").json["data"]["facts"]
    return {row["key"]: row for row in rows}


def test_plain_import_is_usable_but_not_protected(initialised, cli):
    result = cli("profile", "import-extension", str(BACKUP), "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["provenance"] == "resume_extracted"
    listed = {item["key"]: item["value"] for item in data["facts"]}
    assert listed["location.current_city"] == "Pune" and listed["compensation.expected_ctc_lpa"] == 18
    stored = facts(cli)
    assert stored["notice.period"]["provenance"] == "resume_extracted"
    assert stored["extension.qa_bank"]["provenance"] == "resume_extracted"
    human = cli("profile", "import-extension", str(BACKUP))
    assert "location.current_city: Pune" in human.out and "--confirm" in human.out


def test_confirm_marks_the_facts_user_confirmed(initialised, cli):
    cli("profile", "import-extension", str(BACKUP))
    result = cli("profile", "import-extension", str(BACKUP), "--confirm", "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["provenance"] == "user_confirmed" and "notice.period" in data["confirmed"]
    stored = facts(cli)
    assert stored["notice.period"]["provenance"] == "user_confirmed"
    assert stored["location.current_city"]["provenance"] == "user_confirmed"
    event = db.query("SELECT approval FROM audit_events WHERE action = 'profile.import-extension' "
                     "ORDER BY id DESC LIMIT 1")[0]
    assert event["approval"] == "user"


def test_plain_import_never_overwrites_a_confirmed_fact(initialised, cli):
    cli("profile", "set-fact", "location.current_city", "Mumbai", "--provenance", "user_confirmed")
    data = cli("profile", "import-extension", str(BACKUP), "--json").json["data"]
    assert any(item["key"] == "location.current_city" for item in data["conflicts"])
    assert facts(cli)["location.current_city"]["value"] == "Mumbai"
