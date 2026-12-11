"""deps.py: optional dependency import, uv re-exec and loop guard (section 10)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from conftest import ENTRY
from jobpilot import deps
from jobpilot.output import MissingDependencyError

MISSING = "jobpilot_surely_missing_pkg"


@pytest.fixture
def as_cli(monkeypatch):
    """Pretend this process was started as scripts/jobpilot.py app export."""
    monkeypatch.setattr(sys, "argv", [str(ENTRY), "app", "export", "--xlsx", "t.xlsx"])
    monkeypatch.delenv(deps.GUARD_ENV, raising=False)


@pytest.fixture
def recorder(monkeypatch):
    calls = []

    def fake_reexec(command, env):
        calls.append((command, env))
        return 7

    monkeypatch.setattr(deps, "_reexec", fake_reexec)
    return calls


def test_present_module_is_returned():
    assert deps.require("json").__name__ == "json"


def test_missing_without_uv_exits_3(as_cli, recorder, monkeypatch):
    monkeypatch.setattr(deps, "find_uv", lambda: None)
    with pytest.raises(MissingDependencyError) as info:
        deps.require(MISSING, "missing-pkg")
    assert info.value.exit_code == 3
    assert info.value.message == "missing optional dependency missing-pkg: run 'pip install missing-pkg' or install uv"
    assert recorder == []


def test_missing_with_uv_reexecs_once(as_cli, recorder, monkeypatch):
    monkeypatch.setattr(deps, "find_uv", lambda: ["uv"])
    with pytest.raises(SystemExit) as info:
        deps.require(MISSING, "openpyxl")
    assert info.value.code == 7
    command, env = recorder[0]
    assert command == ["uv", "run", "--no-project", "--no-config", "--with", "openpyxl", "python", str(ENTRY.resolve()),
                       "app", "export", "--xlsx", "t.xlsx"]
    assert env[deps.GUARD_ENV] == "openpyxl"


def test_python_m_uv_prefix_is_used(as_cli, recorder, monkeypatch):
    monkeypatch.setattr(deps, "find_uv", lambda: [sys.executable, "-m", "uv"])
    with pytest.raises(SystemExit):
        deps.require(MISSING, "openpyxl")
    assert recorder[0][0][:3] == [sys.executable, "-m", "uv"]


def test_guard_prevents_infinite_loop(as_cli, recorder, monkeypatch):
    monkeypatch.setattr(deps, "find_uv", lambda: ["uv"])
    monkeypatch.setenv(deps.GUARD_ENV, "openpyxl")
    with pytest.raises(MissingDependencyError):
        deps.require(MISSING, "openpyxl")
    assert recorder == []


def test_guard_accumulates_packages(as_cli, recorder, monkeypatch):
    monkeypatch.setattr(deps, "find_uv", lambda: ["uv"])
    monkeypatch.setenv(deps.GUARD_ENV, "openpyxl")
    with pytest.raises(SystemExit):
        deps.require(MISSING, "pdfminer.six")
    command, env = recorder[0]
    assert command[4:8] == ["--with", "openpyxl", "--with", "pdfminer.six"]
    assert env[deps.GUARD_ENV] == "openpyxl,pdfminer.six"


def test_no_reexec_outside_the_cli(recorder, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["pytest"])
    monkeypatch.setattr(deps, "find_uv", lambda: ["uv"])
    with pytest.raises(MissingDependencyError):
        deps.require(MISSING)
    assert recorder == []


def test_find_uv_prefers_path(monkeypatch):
    monkeypatch.setattr(deps, "which_outside_cwd", lambda name: "/opt/bin/uv")
    assert deps.find_uv() == ["/opt/bin/uv"]


def test_find_uv_falls_back_to_python_m_uv(monkeypatch):
    monkeypatch.setattr(deps, "which_outside_cwd", lambda name: None)
    monkeypatch.setattr(deps.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0))
    assert deps.find_uv() == [sys.executable, "-m", "uv"]


def test_find_uv_none_when_unavailable(monkeypatch):
    monkeypatch.setattr(deps, "which_outside_cwd", lambda name: None)
    monkeypatch.setattr(deps.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1))
    assert deps.find_uv() is None

    def boom(*args, **kwargs):
        raise OSError("no python")

    monkeypatch.setattr(deps.subprocess, "run", boom)
    assert deps.find_uv() is None
