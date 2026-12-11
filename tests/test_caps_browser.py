"""`caps check|use` and `browser config|status` (package C)."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date

import pytest

from jobpilot.commands import caps


def _write_manifest(folder, name="Job Autofill (Fictional)", version=3):
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"manifest_version": version, "name": name, "version": "1.0.0",
                "background": {"service_worker": "service-worker-loader.js"}}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "service-worker-loader.js").write_text("// fictional\n", encoding="utf-8")
    return folder


# ----------------------------------------------------------------------------- caps


def test_caps_check_counts_and_limits(jp_env, cli):
    cli("config", "set", "daily_caps.naukri", "2")
    first = cli("caps", "check", "naukri", "--json")
    assert first.code == 0
    assert first.json["data"] == {"board": "naukri", "date": date.today().isoformat(), "used": 0,
                                  "cap": 2, "remaining": 2, "allowed": True}
    assert cli("caps", "use", "naukri", "--json").json["data"]["remaining"] == 1
    last = cli("caps", "use", "naukri", "--json")
    assert last.code == 0 and last.json["data"]["allowed"] is False
    reached = cli("caps", "check", "naukri", "--json")
    assert reached.code == 2 and reached.json["ok"] is False and "cap reached" in reached.json["error"]
    over = cli("caps", "use", "naukri", "--json")
    assert over.code == 0 and over.json["data"]["used"] == 3 and over.json["data"]["remaining"] == 0
    stored = json.loads((jp_env.state / "daily-caps.json").read_text(encoding="utf-8"))
    assert stored == {date.today().isoformat(): {"naukri": 3}}


def test_caps_ats_aliases_share_one_counter(jp_env, cli):
    cli("caps", "use", "greenhouse")
    cli("caps", "use", "Workday")
    assert cli("caps", "check", "ats", "--json").json["data"]["used"] == 2


def test_caps_unknown_board(jp_env, cli):
    result = cli("caps", "check", "monster", "--json")
    assert result.code == 2 and "no daily cap" in result.json["error"]


def test_caps_zero_cap_blocks(jp_env, cli):
    cli("config", "set", "daily_caps.linkedin", "0")
    assert cli("caps", "check", "linkedin").code == 2


def test_caps_reset_by_date_and_pruned(jp_env, cli, monkeypatch):
    old = {f"2026-11-{day:02d}": {"naukri": 9} for day in range(1, 21)}
    jp_env.state.mkdir(parents=True)
    (jp_env.state / "daily-caps.json").write_text(json.dumps(old), encoding="utf-8")
    monkeypatch.setattr(caps, "today", lambda: "2026-12-11")
    assert cli("caps", "check", "naukri", "--json").json["data"]["used"] == 0
    cli("caps", "use", "naukri")
    stored = json.loads((jp_env.state / "daily-caps.json").read_text(encoding="utf-8"))
    assert len(stored) == caps.KEEP_DAYS and stored["2026-12-11"] == {"naukri": 1}


def test_caps_corrupt_file(jp_env, cli):
    jp_env.state.mkdir(parents=True)
    (jp_env.state / "daily-caps.json").write_text("{oops", encoding="utf-8")
    result = cli("caps", "check", "naukri", "--json")
    assert result.code == 2 and "delete it" in result.json["error"]


def test_caps_use_is_audited_when_initialised(initialised, cli):
    cli("caps", "use", "linkedin")
    actions = [event["action"] for event in cli("audit", "list", "--json").json["data"]]
    assert "caps.use" in actions


# -------------------------------------------------------------------------- browser


def _playwright(jp_env) -> dict:
    return json.loads((jp_env.state / "playwright.json").read_text(encoding="utf-8"))


def test_browser_config_default(jp_env, cli):
    result = cli("browser", "config", "--json")
    assert result.code == 0, result.out
    browser = _playwright(jp_env)["browser"]
    assert browser["browserName"] == "chromium"
    assert browser["userDataDir"] == str(jp_env.state / "browser-profile")
    assert browser["launchOptions"] == {"channel": "chromium", "headless": False, "args": []}
    assert _playwright(jp_env)["allowUnrestrictedFileAccess"] is False
    assert _playwright(jp_env)["outputDir"] == str(jp_env.state / "playwright-output")
    assert "isolated" not in browser
    assert result.json["data"]["extension_path"] is None


@pytest.mark.parametrize("with_dist", [False, True])
def test_browser_config_with_extension(jp_env, cli, tmp_path, with_dist):
    source = tmp_path / "my-extension"
    _write_manifest(source / "dist" if with_dist else source)
    result = cli("browser", "config", "--extension", str(source), "--confirm-permissions", "--json")
    assert result.code == 0, result.out
    copy = jp_env.state / "extension" / "job-autofill-fictional"
    assert (copy / "manifest.json").is_file() and (copy / "service-worker-loader.js").is_file()
    args = _playwright(jp_env)["browser"]["launchOptions"]["args"]
    assert args == [f"--disable-extensions-except={copy}", f"--load-extension={copy}"]
    assert cli("config", "get", "extension_path", "--json").json["data"]["extension_path"] == str(copy)
    assert result.json["data"]["extension_loaded"] is True


def test_browser_config_refreshes_copy_on_rerun(jp_env, cli, tmp_path):
    source = _write_manifest(tmp_path / "ext")
    (source / "old.js").write_text("1", encoding="utf-8")
    cli("browser", "config", "--extension", str(source), "--confirm-permissions")
    (source / "old.js").unlink()
    (source / "new.js").write_text("2", encoding="utf-8")
    cli("browser", "config", "--extension", str(source), "--confirm-permissions")
    copy = jp_env.state / "extension" / "job-autofill-fictional"
    assert (copy / "new.js").is_file() and not (copy / "old.js").exists()
    rerun = cli("browser", "config", "--json")
    assert rerun.json["data"]["extension_path"] == str(copy)
    assert len(_playwright(jp_env)["browser"]["launchOptions"]["args"]) == 2


@pytest.mark.parametrize("setup, message", [
    ("missing", "not found"),
    ("no-manifest", "no manifest.json"),
    ("mv2", "Manifest V3"),
    ("bad-json", "cannot read"),
])
def test_browser_config_rejects_bad_extension(jp_env, cli, tmp_path, setup, message):
    folder = tmp_path / "ext"
    if setup != "missing":
        folder.mkdir()
    if setup == "mv2":
        _write_manifest(folder, version=2)
    if setup == "bad-json":
        (folder / "manifest.json").write_text("{", encoding="utf-8")
    result = cli("browser", "config", "--extension", str(folder), "--confirm-permissions", "--json")
    assert result.code == 2 and message in result.json["error"]
    assert not (jp_env.state / "playwright.json").exists()


def test_browser_config_chrome_backend_skips_extension_args(jp_env, cli, tmp_path):
    source = _write_manifest(tmp_path / "ext")
    result = cli("browser", "config", "--extension", str(source), "--backend", "chrome", "--confirm-permissions", "--json")
    data = result.json["data"]
    assert data["backend"] == "chrome" and data["extension_loaded"] is False and data["warnings"]
    launch = _playwright(jp_env)["browser"]["launchOptions"]
    assert launch["channel"] == "chrome" and launch["args"] == []
    assert cli("config", "get", "browser_backend", "--json").json["data"]["browser_backend"] == "chrome"


def test_browser_config_bad_backend(jp_env, cli):
    assert cli("browser", "config", "--backend", "firefox").code == 1


def test_browser_status(jp_env, cli, tmp_path):
    empty = cli("browser", "status", "--json").json["data"]
    assert empty["config_present"] is False and empty["mcp_package"] == "@playwright/mcp@0.0.87"
    assert "/mcp" in empty["reminder"]
    cli("browser", "config", "--extension", str(_write_manifest(tmp_path / "ext")), "--confirm-permissions")
    status = cli("browser", "status", "--json").json["data"]
    assert status["config_present"] is True and status["channel"] == "chromium"
    assert status["extension"]["copy_present"] is True
    assert status["extension"]["in_launch_args"] is True
    assert status["extension"]["name"] == "Job Autofill (Fictional)"
    human = cli("browser", "status")
    assert human.code == 0 and "copy present" in human.out


def test_browser_status_reports_invalid_config(jp_env, cli):
    jp_env.state.mkdir(parents=True)
    (jp_env.state / "playwright.json").write_text("nope", encoding="utf-8")
    status = cli("browser", "status", "--json").json["data"]
    assert status["config_present"] is False and "not valid JSON" in status["config_problem"]


def test_browser_config_keeps_doctor_happy(initialised, cli, tmp_path):
    cli("browser", "config", "--extension", str(_write_manifest(tmp_path / "ext")), "--confirm-permissions")
    checks = {c["name"]: c["status"] for c in cli("doctor", "--json").json["data"]["checks"]}
    assert checks["extension"] == "ok" and checks["browser"] == "ok" and checks["config"] == "ok"


# ------------------------------------------------- extension copy hardening (M9)


def _manifest_with_permissions(folder):
    _write_manifest(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    manifest.update({"permissions": ["storage", "scripting"], "host_permissions": ["<all_urls>"]})
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def test_extension_copy_needs_confirmation_when_not_interactive(jp_env, cli, tmp_path):
    source = _manifest_with_permissions(tmp_path / "ext")
    result = cli("browser", "config", "--extension", str(source), "--json")
    assert result.code == 1 and "--confirm-permissions" in result.json["error"]
    data = result.json["data"]
    assert data["needs_confirmation"] is True
    assert data["permissions"] == ["storage", "scripting"] and data["host_permissions"] == ["<all_urls>"]
    assert not (jp_env.state / "extension").exists()
    assert not (jp_env.state / "playwright.json").exists()


def test_extension_permissions_are_reported(jp_env, cli, tmp_path):
    source = _manifest_with_permissions(tmp_path / "ext")
    result = cli("browser", "config", "--extension", str(source), "--confirm-permissions", "--json")
    assert result.json["data"]["extension_permissions"] == {"permissions": ["storage", "scripting"],
                                                            "host_permissions": ["<all_urls>"]}
    human = cli("browser", "config", "--extension", str(source), "--confirm-permissions")
    assert "host_permissions: <all_urls>" in human.out


def test_stable_copy_rerun_needs_no_confirmation(jp_env, cli, tmp_path):
    source = _write_manifest(tmp_path / "ext")
    assert cli("browser", "config", "--extension", str(source), "--confirm-permissions").code == 0
    assert cli("browser", "config", "--json").code == 0


def _symlink_or_skip(link, target, directory):
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")


def test_extension_with_symlink_inside_is_refused(jp_env, cli, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("private", encoding="utf-8")
    source = _write_manifest(tmp_path / "ext")
    _symlink_or_skip(source / "leak.txt", secret, False)
    result = cli("browser", "config", "--extension", str(source), "--confirm-permissions", "--json")
    assert result.code == 2 and "symlink" in result.json["error"]
    assert not (jp_env.state / "extension").exists()


def test_symlinked_extension_folder_is_refused(jp_env, cli, tmp_path):
    real = _write_manifest(tmp_path / "real-ext")
    link = tmp_path / "link-ext"
    _symlink_or_skip(link, real, True)
    result = cli("browser", "config", "--extension", str(link), "--confirm-permissions", "--json")
    assert result.code == 2 and "symlink" in result.json["error"]


def test_source_containing_state_dir_is_refused(jp_env, cli):
    source = _write_manifest(jp_env.state.parent)
    result = cli("browser", "config", "--extension", str(source), "--confirm-permissions", "--json")
    assert result.code == 2 and "state dir" in result.json["error"]


def test_failed_swap_restores_old_copy(jp_env, cli, tmp_path, monkeypatch):
    from jobpilot.commands import browser

    source = _write_manifest(tmp_path / "ext")
    cli("browser", "config", "--extension", str(source), "--confirm-permissions")
    copy = jp_env.state / "extension" / "job-autofill-fictional"
    (source / "new.js").write_text("2", encoding="utf-8")
    real_replace = browser.os.replace

    def flaky(src, dst):
        if str(src).endswith("copy") and ".staging-" in str(src):
            raise OSError("disk full")
        return real_replace(src, dst)

    monkeypatch.setattr(browser.os, "replace", flaky)
    result = cli("browser", "config", "--extension", str(source), "--confirm-permissions", "--json")
    assert result.code != 0
    assert (copy / "manifest.json").is_file() and not (copy / "new.js").exists()
    assert [p.name for p in copy.parent.iterdir()] == ["job-autofill-fictional"]


def test_link_check_runs_without_symlink_privileges(jp_env, cli, tmp_path, monkeypatch):
    """Windows CI often cannot create symlinks; simulate one to cover the walk."""
    from jobpilot.commands import browser

    source = _write_manifest(tmp_path / "ext")
    (source / "node_modules").mkdir()
    (source / "node_modules" / "pnpm-link").write_text("ignored", encoding="utf-8")
    monkeypatch.setattr(browser, "_is_link", lambda path: path.name in {"pnpm-link", "service-worker-loader.js"})
    result = cli("browser", "config", "--extension", str(source), "--confirm-permissions", "--json")
    assert result.code == 2 and "service-worker-loader.js is a symlink" in result.json["error"]


@pytest.mark.skipif(sys.platform != "win32", reason="directory junctions are Windows-only")
def test_junction_extension_folder_is_refused(jp_env, cli, tmp_path):
    real = _write_manifest(tmp_path / "real-ext")
    link = tmp_path / "junction-ext"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)],
                          capture_output=True, text=True, check=False)
    if made.returncode != 0:
        pytest.skip(f"could not create a junction: {made.stderr.strip()}")
    result = cli("browser", "config", "--extension", str(link), "--confirm-permissions", "--json")
    assert result.code == 2 and "junction" in result.json["error"]
