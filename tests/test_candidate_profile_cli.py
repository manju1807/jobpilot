"""`profile` CLI verbs: show, set-fact, confirm, import-resume, import/export-extension, audit."""

from __future__ import annotations

import json
from pathlib import Path

from jobpilot import db
from jobpilot.profile import extension_backup

FIXTURES = Path(__file__).parent / "fixtures"
BASIC = FIXTURES / "resume_basic.md"
BACKUP = FIXTURES / "extension_backup_v2.json"


def _facts(cli) -> dict:
    result = cli("profile", "show", "--json")
    assert result.code == 0, result.out
    return {f["key"]: f for f in result.json["data"]["facts"]}


def _audit_actions(workspace: Path) -> list[str]:
    conn = db.connect(workspace)
    try:
        rows = db.query("SELECT action FROM audit_events ORDER BY id", conn=conn)
    finally:
        conn.close()
    return [row["action"] for row in rows]


def test_profile_needs_init(cli):
    result = cli("profile", "show", "--json")
    assert result.code == 4


def test_show_empty_profile(initialised, cli):
    result = cli("profile", "show")
    assert result.code == 0
    assert "No facts yet" in result.out
    assert cli("profile", "show", "--json").json["data"] == {"version": 1, "facts": []}


def test_set_fact_parses_json_and_records_provenance(initialised, cli):
    result = cli("profile", "set-fact", "compensation.expected_ctc_lpa", "18.5",
                 "--provenance", "user_confirmed", "--source", "chat", "--json")
    assert result.code == 0 and result.json["data"]["change"] == "created"
    fact = _facts(cli)["compensation.expected_ctc_lpa"]
    assert fact["value"] == 18.5 and fact["provenance"] == "user_confirmed" and fact["source"] == "chat"
    again = cli("profile", "set-fact", "compensation.expected_ctc_lpa", "18.5",
                "--provenance", "user_confirmed", "--source", "chat", "--json")
    assert again.json["data"]["change"] == "unchanged"
    assert _audit_actions(initialised.workspace).count("profile.set-fact") == 1


def test_set_fact_rejects_bad_key_and_provenance(initialised, cli):
    assert cli("profile", "set-fact", "Bad Key", "x", "--provenance", "unknown").code == 2
    assert cli("profile", "set-fact", "a.b", "x", "--provenance", "guess").code == 1


def test_confirm_flips_provenance(initialised, cli):
    cli("profile", "set-fact", "skills.go", '{"name": "go"}', "--provenance", "ai_inferred")
    result = cli("profile", "confirm", "skills.go", "--json")
    assert result.code == 0
    assert result.json["data"]["confirmed"][0] == {"key": "skills.go", "from": "ai_inferred",
                                                   "to": "user_confirmed"}
    assert _facts(cli)["skills.go"]["provenance"] == "user_confirmed"
    assert "profile.confirm" in _audit_actions(initialised.workspace)


def test_confirm_unknown_key_fails(initialised, cli):
    result = cli("profile", "confirm", "skills.nothing", "--json")
    assert result.code == 2 and result.json["data"] == {"missing": ["skills.nothing"]}


def test_import_resume_extracts_and_registers(initialised, cli):
    result = cli("profile", "import-resume", str(BASIC), "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["registered"] and data["resume"]["kind"] == "original"
    stored = Path(data["resume"]["path"])
    assert stored.parent == initialised.workspace / "resumes" / "original"
    assert stored.read_bytes() == BASIC.read_bytes()
    facts = _facts(cli)
    assert facts["contact.email"]["provenance"] == "resume_extracted"
    assert facts["experience.total_months"]["value"] > 0
    again = cli("profile", "import-resume", str(BASIC), "--json").json["data"]
    assert not again["registered"] and again["created"] == [] and again["updated"] == []


def test_import_resume_keeps_confirmed_values_as_conflicts(initialised, cli):
    cli("profile", "set-fact", "contact.email", "other@example.com", "--provenance", "user_confirmed")
    data = cli("profile", "import-resume", str(BASIC), "--json").json["data"]
    conflict = next(c for c in data["conflicts"] if c["key"] == "contact.email")
    assert conflict["kept"] == "other@example.com"
    assert conflict["incoming"] == "meera.kulkarni@example.com"
    assert _facts(cli)["contact.email"]["value"] == "other@example.com"


def test_import_resume_missing_file(initialised, cli):
    assert cli("profile", "import-resume", "nope.md").code == 1  # missing file: usage
    assert cli("profile", "import-extension", "nope.json").code == 1
    assert cli("resume", "add", "nope.md").code == 1


def test_import_extension_then_reimport_merges_qa_bank(initialised, cli, tmp_path):
    first = cli("profile", "import-extension", str(BACKUP), "--json")
    assert first.code == 0, first.out
    assert first.json["data"]["qa_bank"]["total"] == 2
    facts = _facts(cli)
    assert facts["compensation.current_ctc_lpa"]["value"] == 12.5
    assert facts["notice.period"]["provenance"] == "resume_extracted"  # not confirmed until --confirm
    changed = json.loads(BACKUP.read_text(encoding="utf-8"))
    changed["qa_bank"] = [{"label_variants": ["Why this company"], "answer": "New answer", "type": "text"},
                          {"label_variants": ["Shift timing ok?"], "answer": "Yes", "type": "radio"}]
    second_file = tmp_path / "second.json"
    second_file.write_text(json.dumps(changed), encoding="utf-8")
    second = cli("profile", "import-extension", str(second_file), "--json").json["data"]
    assert second["qa_bank"] == {"matched": 1, "added": 1, "answers_changed": 1, "kept": 2, "total": 3}
    qa = _facts(cli)["extension.qa_bank"]["value"]
    assert [entry["id"] for entry in qa][:2] == ["qa1", "qa2"]


def test_import_extension_rejects_invalid_and_large_files(initialised, cli, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"format": "job-autofill-india", "version": 2}', encoding="utf-8")
    result = cli("profile", "import-extension", str(bad), "--json")
    assert result.code == 2 and "profile" in result.json["error"]
    broken = tmp_path / "broken.json"
    broken.write_text("{nope", encoding="utf-8")
    assert cli("profile", "import-extension", str(broken)).code == 2
    big = tmp_path / "big.json"
    big.write_text(" " * (extension_backup.MAX_IMPORT_BYTES + 1), encoding="utf-8")
    assert cli("profile", "import-extension", str(big)).code == 2


def test_export_extension_uses_only_trusted_facts(initialised, cli, tmp_path):
    cli("profile", "import-resume", str(BASIC))
    cli("profile", "set-fact", "compensation.expected_ctc_lpa", "40", "--provenance", "ai_inferred")
    out = tmp_path / "backup.json"
    result = cli("profile", "export-extension", "--out", str(out), "--json")
    assert result.code == 0, result.out
    assert "compensation.expected_ctc_lpa" in result.json["data"]["excluded_untrusted"]
    backup = json.loads(out.read_text(encoding="utf-8"))
    assert extension_backup.validate_backup(backup) == []
    assert backup["profile"]["compensation"]["expected_ctc_lpa"] == ""
    assert backup["profile"]["contact"]["email"] == "meera.kulkarni@example.com"
    assert "react" in backup["profile"]["experience"]["skills"]


def test_export_extension_default_path(initialised, cli):
    result = cli("profile", "export-extension", "--json")
    path = Path(result.json["data"]["out"])
    assert path.parent == (initialised.workspace / "profile").resolve()
    assert path.name.startswith("extension-backup-")


def test_audit_reports_missing_conflicts_and_ai_inferred(initialised, cli):
    cli("profile", "import-resume", str(BASIC))
    cli("profile", "set-fact", "identity.name", "Someone Else", "--provenance", "user_confirmed")
    cli("profile", "set-fact", "skills.go", '{"name": "go"}', "--provenance", "ai_inferred")
    data = cli("profile", "audit", "--json").json["data"]
    needs = {item["need"] for item in data["missing"]}
    assert "notice.period" in needs and "compensation.current_ctc_lpa" not in needs
    assert any(c["key"] == "identity.name" for c in data["conflicts"])
    assert data["ai_inferred"] == {"count": 1, "keys": ["skills.go"]}
    assert data["resume"]["id"] == 1


def test_audit_india_region_requires_ctc(initialised, cli):
    cli("config", "set", "region", "india")
    needs = {item["need"] for item in cli("profile", "audit", "--json").json["data"]["missing"]}
    assert {"compensation.current_ctc_lpa", "compensation.expected_ctc_lpa"} <= needs
    assert "Missing (" in cli("profile", "audit").out
