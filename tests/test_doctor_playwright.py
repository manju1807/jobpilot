"""doctor's playwright and chromium checks (the Node probe is stubbed)."""

from __future__ import annotations

import json

import pytest

from jobwise import playwright_env
from jobwise.commands import core

FOUND = {"package": "@playwright/mcp@0.0.87", "cached": "/cache/_npx/x/node_modules", "playwright": "1.66.0",
         "chromium_wanted": "1259", "browsers_dir": "/pw", "chromium_installed": ["1259"]}


@pytest.fixture(autouse=True)
def _not_store_python(monkeypatch, tmp_path):
    monkeypatch.setattr(playwright_env, "sandboxed_python", lambda: False)
    monkeypatch.setattr(playwright_env.Path, "home", classmethod(lambda cls: tmp_path))


def _checks(monkeypatch, found):
    monkeypatch.setattr(playwright_env, "probe", lambda: found)
    return {c["name"]: c for c in core.check_playwright()}


def test_all_installed(monkeypatch):
    checks = _checks(monkeypatch, FOUND)
    assert checks["playwright"]["status"] == "ok" and checks["chromium"]["status"] == "ok"


def test_package_not_downloaded(monkeypatch):
    checks = _checks(monkeypatch, {**FOUND, "cached": None, "chromium_wanted": None, "playwright": None})
    assert checks["playwright"]["status"] == "warn"
    assert "npx -y @playwright/mcp@0.0.87" in checks["playwright"]["fix"]


def test_wrong_or_missing_chromium(monkeypatch):
    old = _checks(monkeypatch, {**FOUND, "chromium_installed": ["1100"]})["chromium"]
    assert old["status"] == "warn" and "playwright@1.66.0 install chromium" in old["fix"]
    none = _checks(monkeypatch, {**FOUND, "chromium_installed": []})["chromium"]
    assert none["status"] == "warn"


def test_no_node_skips(monkeypatch):
    checks = _checks(monkeypatch, None)
    assert checks["playwright"]["status"] == "skip" and "chromium" not in checks


def test_store_python_points_to_the_node_probe(monkeypatch):
    monkeypatch.setattr(playwright_env, "sandboxed_python", lambda: True)
    checks = _checks(monkeypatch, {**FOUND, "cached": None})
    assert checks["playwright"]["status"] == "skip" and "probe.mjs" in checks["playwright"]["fix"]


def test_notes_the_claude_code_playwright_plugin(monkeypatch, tmp_path):
    plugins = tmp_path / ".claude" / "plugins"
    plugins.mkdir(parents=True)
    (plugins / "installed_plugins.json").write_text(json.dumps({"plugins": {"playwright@claude-plugins": []}}))
    detail = _checks(monkeypatch, FOUND)["playwright"]["detail"]
    assert "playwright@claude-plugins" in detail
