"""The built-in Job Autofill India extension ships with the plugin and loads by keyword."""

from __future__ import annotations

import json
import re

from conftest import REPO_ROOT

BUNDLE = REPO_ROOT / "integrations" / "extension" / "job-autofill-india"


def _manifest() -> dict:
    return json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))


def test_bundle_is_a_built_mv3_extension_with_its_licence():
    manifest = _manifest()
    assert manifest["manifest_version"] == 3
    assert manifest["name"] == "Job Autofill India"
    assert (BUNDLE / manifest["background"]["service_worker"]).is_file()
    assert (BUNDLE / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    for script in manifest.get("content_scripts", []):
        for path in script.get("js", []):
            assert (BUNDLE / path).is_file(), path


def test_bundle_matches_its_provenance_note_and_notice():
    version = _manifest()["version"]
    readme = (REPO_ROOT / "integrations" / "extension" / "README.md").read_text(encoding="utf-8")
    assert re.search(rf"\| Version \| {re.escape(version)} \|", readme)
    notice = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
    assert f"Job Autofill India {version}" in notice


def test_bundle_has_no_remote_code_or_source_maps():
    for path in BUNDLE.rglob("*"):
        assert path.suffix != ".map", path
        if path.suffix in {".js", ".html"}:
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"<script[^>]+src=[\"']https?://", text), path
            assert "eval(" not in text, path


def test_extension_bundled_keyword_loads_the_built_in_extension(jp_env, cli):
    asked = cli("browser", "config", "--extension", "bundled", "--json")
    assert asked.code == 1 and asked.json["data"]["needs_confirmation"]
    assert asked.json["data"]["extension_name"] == "Job Autofill India"
    assert "<all_urls>" in asked.json["data"]["host_permissions"]
    assert not (jp_env.state / "extension").exists()

    loaded = cli("browser", "config", "--extension", "BUNDLED", "--confirm-permissions", "--json")
    assert loaded.code == 0, loaded.out
    copy = jp_env.state / "extension" / "job-autofill-india" / "manifest.json"
    assert copy.is_file()

    status = cli("browser", "status", "--json").json["data"]["extension"]
    assert status["version"] == status["bundled"]["version"] == _manifest()["version"]
    assert status["copy_present"] and status["in_launch_args"]


def test_doctor_warns_when_the_loaded_copy_is_older_than_the_bundle(jp_env, cli):
    assert cli("browser", "config", "--extension", "bundled", "--confirm-permissions", "--json").code == 0
    ok = {c["name"]: c for c in cli("doctor", "--json").json["data"]["checks"]}["extension"]
    assert ok["status"] == "ok" and "Job Autofill India" in ok["detail"]

    copy = jp_env.state / "extension" / "job-autofill-india" / "manifest.json"
    manifest = json.loads(copy.read_text(encoding="utf-8"))
    copy.write_text(json.dumps({**manifest, "version": "0.0.1"}), encoding="utf-8")
    stale = {c["name"]: c for c in cli("doctor", "--json").json["data"]["checks"]}["extension"]
    assert stale["status"] == "warn" and "/jobwise:add-extension" in stale["fix"]
