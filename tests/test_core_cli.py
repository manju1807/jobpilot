"""CLI root: init, doctor, status, export, delete-all, global flags and exit codes."""

from __future__ import annotations

import jobpilot
import json
import types

import pytest

from jobpilot import cli as cli_module
from jobpilot import db, output, paths

WORKSPACE_DIRS = ["profile", "resumes/original", "resumes/tailored", "jobs", "applications",
                  "contacts", "reports", "audit"]


# ----------------------------------------------------------------------------- init


def test_init_creates_everything(jp_env, cli):
    result = cli("init", "--json")
    assert result.code == 0
    data = result.json["data"]
    assert result.json["ok"] is True and result.json["error"] is None
    assert data["schema_version"] == db.latest_version() and data["already_initialised"] is False
    for sub in WORKSPACE_DIRS:
        assert (jp_env.workspace / sub).is_dir(), sub
    assert (jp_env.workspace / "jobpilot.db").is_file()
    config = json.loads((jp_env.state / "config.json").read_text(encoding="utf-8"))
    assert config["region"] == "global" and config["currency"] == "USD"
    assert config["daily_caps"] == {"naukri": 10, "linkedin": 5, "ats": 15}
    assert config["schema_version"] == db.latest_version()
    assert config["workspace"] == str(jp_env.workspace.resolve())


def test_init_is_idempotent(jp_env, cli):
    cli("init")
    config_before = (jp_env.state / "config.json").read_text(encoding="utf-8")
    again = cli("init", "--json")
    assert again.code == 0
    assert again.json["data"]["already_initialised"] is True
    assert again.json["data"]["created"] == []
    assert again.json["data"]["config_updated"] is False
    assert (jp_env.state / "config.json").read_text(encoding="utf-8") == config_before
    events = cli("audit", "list", "--json").json["data"]
    assert [e["action"] for e in events] == ["init"]


def test_init_keeps_user_settings(jp_env, cli):
    cli("init")
    cli("config", "set", "region", "india")
    cli("init")
    assert paths.load_config()["region"] == "india"


def test_init_with_workspace_flag_is_remembered(jp_env, cli, monkeypatch, tmp_path):
    target = tmp_path / "chosen"
    assert cli("init", "--workspace", str(target)).code == 0
    monkeypatch.delenv("JOBPILOT_HOME")
    status = cli("status", "--json")
    assert status.code == 0
    assert status.json["data"]["workspace"] == str(target.resolve())
    assert status.json["data"]["workspace_source"] == "config"


def test_human_output(jp_env, cli):
    result = cli("init")
    assert "JobPilot initialised." in result.out
    assert cli("init").out.startswith("JobPilot already initialised.")


# --------------------------------------------------------------------------- status


def test_status_requires_init(jp_env, cli):
    result = cli("status", "--json")
    assert result.code == 4
    assert result.json["ok"] is False and "not initialised" in result.json["error"]
    human = cli("status")
    assert human.code == 4 and human.err.startswith("error: JobPilot is not initialised")


def test_status_counts(initialised, cli):
    from jobpilot import db

    now = db.utc_now()
    job = db.insert("jobs", {"title": "QA Engineer", "first_seen": now, "last_seen": now})
    db.insert("applications", {"job_id": job, "status": "applied"})
    data = cli("status", "--json").json["data"]
    assert data["counts"]["jobs"] == 1 and data["counts"]["applications"] == 1
    assert data["jobs_by_status"] == {"new": 1}
    assert data["applications_by_status"] == {"applied": 1}
    assert data["schema_version"] == db.latest_version() and data["region"] == "global"


# --------------------------------------------------------------------------- doctor


def _checks(result) -> dict:
    return {check["name"]: check for check in result.json["data"]["checks"]}


def test_doctor_before_init(jp_env, cli):
    result = cli("doctor", "--json")
    assert result.code == 0
    data = result.json["data"]
    assert data["healthy"] is False
    checks = _checks(result)
    assert {"python", "uv", "node", "npx", "workspace", "database", "config", "extension", "browser"} <= set(checks)
    assert checks["python"]["status"] == "ok" and checks["python"]["fix"] is None
    assert checks["workspace"]["status"] == "fail" and checks["workspace"]["fix"]
    assert checks["database"]["status"] == "fail"
    assert checks["config"]["status"] == "warn"
    assert not (jp_env.workspace / "jobpilot.db").exists(), "doctor must not create the database"


def test_doctor_after_init(initialised, cli):
    result = cli("doctor", "--json")
    checks = _checks(result)
    assert result.json["data"]["healthy"] is True
    for name in ("python", "workspace", "database", "config", "caps"):
        assert checks[name]["status"] == "ok", checks[name]
    assert checks["extension"]["status"] == "skip"
    assert checks["browser"]["status"] == "skip"
    for check in checks.values():
        assert check["status"] in ("ok", "warn", "fail", "skip")
        assert check["status"] == "ok" or check["fix"]


def test_doctor_extension_and_browser(initialised, cli, tmp_path):
    ext = tmp_path / "ext"
    ext.mkdir()
    cli("config", "set", "extension_path", str(ext))
    assert _checks(cli("doctor", "--json"))["extension"]["status"] == "warn"
    (ext / "manifest.json").write_text("{}", encoding="utf-8")
    assert _checks(cli("doctor", "--json"))["extension"]["status"] == "ok"
    (initialised.state / "playwright.json").write_text("{broken", encoding="utf-8")
    assert _checks(cli("doctor", "--json"))["browser"]["status"] == "warn"
    (initialised.state / "playwright.json").write_text("{}", encoding="utf-8")
    assert _checks(cli("doctor", "--json"))["browser"]["status"] == "ok"


def test_doctor_reports_bad_config(initialised, cli):
    (initialised.state / "config.json").write_text('{"apply_mode": "yolo"}', encoding="utf-8")
    assert _checks(cli("doctor", "--json"))["config"]["status"] == "warn"
    (initialised.state / "config.json").write_text("{nope", encoding="utf-8")
    assert _checks(cli("doctor", "--json"))["config"]["status"] == "fail"


def test_doctor_human_output(initialised, cli):
    out = cli("doctor").out
    assert out.startswith(f"JobPilot {jobpilot.__version__} doctor")
    assert "[  ok] python" in out and "fix:" in out


# --------------------------------------------------------------------------- export


def test_export_writes_tables_and_profile(initialised, cli, tmp_path):
    profile = initialised.workspace / "profile"
    (profile / "profile.json").write_text('{"name": "Asha Rao"}', encoding="utf-8")
    (profile / "notes").mkdir()
    (profile / "notes" / "a.md").write_text("hello", encoding="utf-8")
    out = tmp_path / "export"
    result = cli("export", "--out", str(out), "--json")
    assert result.code == 0
    data = result.json["data"]
    assert data["profile_files"] == 2
    for table in ("candidate_facts", "jobs", "applications", "audit_events", "schema_meta", "offers"):
        assert isinstance(json.loads((out / f"{table}.json").read_text(encoding="utf-8")), list)
    assert (out / "profile" / "notes" / "a.md").read_text(encoding="utf-8") == "hello"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format"] == "jobpilot-export" and manifest["tables"]["schema_meta"] == 1
    events = cli("audit", "list", "--json").json["data"]
    assert events[0]["action"] == "export" and events[0]["approval"] == "user"


def test_export_default_location(initialised, cli):
    result = cli("export", "--json")
    target = result.json["data"]["out"]
    assert target.startswith(str(initialised.workspace.resolve() / "exports"))


def test_export_refuses_non_empty_folder(initialised, cli, tmp_path):
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "keep.txt").write_text("x", encoding="utf-8")
    result = cli("export", "--out", str(tmp_path / "busy"), "--json")
    assert result.code == 2 and result.json["ok"] is False


def test_export_requires_init(jp_env, cli, tmp_path):
    assert cli("export", "--out", str(tmp_path / "x")).code == 4
    assert not (tmp_path / "x").exists()


# ----------------------------------------------------------------------- delete-all


def test_delete_all_refuses_without_yes(initialised, cli):
    result = cli("delete-all", "--json")
    assert result.code == 1
    assert result.json["ok"] is False and "--yes" in result.json["error"]
    would = result.json["data"]["would_delete"]
    assert str(initialised.workspace.resolve() / "jobpilot.db") in would
    assert (initialised.workspace / "jobpilot.db").exists()


def test_delete_all_with_yes(initialised, cli):
    keep = initialised.workspace / "unrelated.txt"
    keep.write_text("not JobPilot's", encoding="utf-8")
    cli("export")
    result = cli("delete-all", "--yes")
    assert result.code == 0
    assert result.out.startswith("Deleting permanently:")
    assert "jobpilot.db" in result.out
    assert not (initialised.workspace / "jobpilot.db").exists()
    assert not (initialised.workspace / "profile").exists()
    assert not (initialised.workspace / "exports").exists()
    assert keep.exists(), "only JobPilot's own items are removed"
    assert (initialised.state / "config.json").exists()
    assert cli("status").code == 4


def test_delete_all_include_state(initialised, cli):
    (initialised.state / "browser-profile").mkdir()
    result = cli("delete-all", "--yes", "--include-state", "--json")
    assert result.code == 0
    deleted = result.json["data"]["deleted"]
    assert str(initialised.state.resolve() / "config.json") in deleted
    assert not (initialised.state / "config.json").exists()
    assert not (initialised.state / "browser-profile").exists()


def test_delete_all_refuses_folders_without_the_marker(jp_env, cli, tmp_path):
    other = tmp_path / "not-a-workspace"
    (other / "jobs").mkdir(parents=True)
    (other / "jobpilot.db").write_text("", encoding="utf-8")
    result = cli("--workspace", str(other), "delete-all", "--yes", "--include-state", "--json")
    assert result.code == 2 and ".jobpilot-workspace" in result.json["error"]
    assert result.json["data"]["deleted"] == []
    assert (other / "jobs").is_dir() and (other / "jobpilot.db").exists()


def test_init_writes_marker_and_delete_all_removes_it_last(initialised, cli):
    marker = initialised.workspace / ".jobpilot-workspace"
    assert json.loads(marker.read_text(encoding="utf-8"))["format"] == "jobpilot-workspace"
    would = cli("delete-all", "--json").json["data"]["would_delete"]
    assert would[-1] == str(initialised.workspace.resolve() / ".jobpilot-workspace")
    assert cli("delete-all", "--yes").code == 0
    assert not marker.exists()


def test_init_adds_marker_to_an_older_workspace(initialised, cli):
    marker = initialised.workspace / ".jobpilot-workspace"
    marker.unlink()
    assert cli("delete-all", "--yes", "--json").code == 2
    assert (initialised.workspace / "jobpilot.db").exists()
    assert str(marker) in cli("init", "--json").json["data"]["created"]
    assert cli("delete-all", "--yes", "--json").code == 0


def test_delete_all_refuses_home_folder(jp_env, cli):
    (jp_env.home / "jobpilot.db").write_text("", encoding="utf-8")
    result = cli("--workspace", str(jp_env.home), "delete-all", "--yes", "--json")
    assert result.code == 2
    assert (jp_env.home / "jobpilot.db").exists()


def test_delete_all_when_nothing_exists(jp_env, cli):
    result = cli("delete-all", "--yes", "--json")
    assert result.code == 2 and result.json["data"]["deleted"] == []


# ------------------------------------------------------------- global flags and exits


def test_json_flag_anywhere(initialised, cli):
    assert cli("--json", "status").json["ok"] is True
    assert cli("status", "--json").json["ok"] is True


def test_workspace_equals_form(jp_env, cli, tmp_path):
    target = tmp_path / "eq"
    assert cli(f"--workspace={target}", "init").code == 0
    assert (target / "jobpilot.db").exists()
    assert paths.workspace_source() != "flag", "the flag must not leak past one run"


@pytest.mark.parametrize("argv", [["--workspace"], ["--workspace", " ", "status"], ["nope"], [], ["config"],
                                  ["status", "--bogus"]])
def test_usage_errors_exit_1(jp_env, cli, argv):
    result = cli(*argv, "--json") if argv else cli("--json")
    assert result.code == 1
    assert result.json["ok"] is False and result.json["error"]


def test_help_and_version(jp_env, cli):
    assert cli("--help").code == 0
    version = cli("--version")
    assert version.code == 0 and jobpilot.__version__ in version.out


def test_command_discovery_registers_f_groups():
    parser = cli_module.build_parser()
    choices = parser._subparsers._group_actions[0].choices  # noqa: SLF001 - introspection in a test
    assert {"init", "doctor", "status", "export", "delete-all", "config", "audit", "envelope"} <= set(choices)


def _fake_module():
    def register(subparsers):
        for name, error in (
            ("raise-usage", output.UsageError("bad usage")),
            ("raise-validation", output.ValidationError("bad value", data={"field": "x"})),
            ("raise-dependency", output.MissingDependencyError("missing optional dependency x")),
            ("raise-uninit", output.NotInitialisedError("not initialised")),
            ("raise-locked", output.LockedFileError("locked")),
            ("raise-permission", PermissionError(13, "denied", "tracker.xlsx")),
            ("raise-bug", RuntimeError("boom")),
        ):
            sub = subparsers.add_parser(name)
            sub.set_defaults(func=lambda args, error=error: (_ for _ in ()).throw(error))
        custom = subparsers.add_parser("custom-result")
        custom.set_defaults(func=lambda args: output.Result(data={"file": "t (updated).xlsx"},
                                                            error="file was open", exit_code=5))

    return types.SimpleNamespace(register=register)


@pytest.mark.parametrize(
    "verb, code",
    [("raise-usage", 1), ("raise-validation", 2), ("raise-dependency", 3), ("raise-uninit", 4),
     ("raise-locked", 5), ("raise-permission", 5), ("raise-bug", 1), ("custom-result", 5)],
)
def test_exit_codes_and_envelope(jp_env, cli, monkeypatch, verb, code):
    original = cli_module.discover_command_modules
    monkeypatch.setattr(cli_module, "discover_command_modules", lambda: [*original(), _fake_module()])
    result = cli(verb, "--json")
    assert result.code == code
    envelope = result.json
    assert set(envelope) == {"ok", "data", "error"}
    assert envelope["ok"] is False and envelope["error"]
    human = cli(verb)
    assert human.code == code and "error:" in human.err


def test_debug_env_reraises(jp_env, cli, monkeypatch):
    original = cli_module.discover_command_modules
    monkeypatch.setattr(cli_module, "discover_command_modules", lambda: [*original(), _fake_module()])
    monkeypatch.setenv("JOBPILOT_DEBUG", "1")
    with pytest.raises(RuntimeError):
        cli("raise-bug")


def test_render_human_shapes():
    assert output.render_human({}) == "(empty)"
    assert output.render_human([]) == "(none)"
    assert output.render_human({"a": None, "b": True, "c": [1, {"d": 2}]}) == "a: -\nb: yes\nc:\n  - 1\n  -\n    d: 2"


# ----------------------------------------------------------------------- subprocess


def test_subprocess_roundtrip(cli_subprocess, jp_env):
    first = cli_subprocess("init", "--json")
    assert first.code == 0, first.err
    assert json.loads(first.out)["data"]["schema_version"] == db.latest_version()
    status = cli_subprocess("status", "--json")
    assert status.code == 0 and json.loads(status.out)["ok"] is True
    assert cli_subprocess("delete-all").code == 1


def test_subprocess_not_initialised_exit_4(cli_subprocess):
    result = cli_subprocess("status")
    assert result.code == 4 and "not initialised" in result.err
