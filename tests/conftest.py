"""Shared pytest fixtures for JobPilot.

* ``jp_env``: an isolated workspace, state dir and home folder (via env vars), so no
  test ever touches the real ~/JobPilot or ~/.jobpilot.
* ``cli``: run the CLI in-process -> CliResult(code, out, err, json).
* ``cli_subprocess``: run scripts/jobpilot.py in a fresh Python process.
* ``initialised``: ``jp_env`` after a successful ``init``.

Tests that need another package's command go through ``cli_subprocess`` and are
marked ``@pytest.mark.integration``.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
ENTRY = SCRIPTS_DIR / "jobpilot.py"
SUBPROCESS_TIMEOUT_SECONDS = 120

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "integration: needs commands from other work packages (run after merge)"
    )


@dataclass
class JobPilotEnv:
    root: Path
    workspace: Path
    state: Path
    home: Path
    env: dict = field(default_factory=dict)


@dataclass
class CliResult:
    code: int
    out: str
    err: str

    @property
    def json(self) -> Any:
        return json.loads(self.out)


@pytest.fixture
def jp_env(tmp_path, monkeypatch) -> JobPilotEnv:
    """Isolated workspace, state dir and home folder for one test."""
    home = tmp_path / "home"
    home.mkdir()
    env = JobPilotEnv(
        root=tmp_path,
        workspace=tmp_path / "workspace",
        state=tmp_path / "state",
        home=home,
    )
    values = {
        "JOBPILOT_HOME": str(env.workspace),
        "JOBPILOT_STATE": str(env.state),
        "HOME": str(home),
        "USERPROFILE": str(home),
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    for key in ("JOBPILOT_UV_WITH", "JOBPILOT_DEBUG", "JOBPILOT_GUARD"):
        monkeypatch.delenv(key, raising=False)
    env.env = values
    return env


def run_in_process(*args: str, stdin: str | None = None) -> CliResult:
    """Run jobpilot.cli.main() in this process and capture its output."""
    from jobpilot import cli

    out, err = io.StringIO(), io.StringIO()
    old_stdin = sys.stdin
    sys.stdin = io.StringIO(stdin or "")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([str(arg) for arg in args])
    finally:
        sys.stdin = old_stdin
    return CliResult(code=code, out=out.getvalue(), err=err.getvalue())


def run_subprocess(*args: str, stdin: str | None = None, env: dict | None = None) -> CliResult:
    """Run scripts/jobpilot.py in a fresh interpreter."""
    proc_env = {**os.environ, **(env or {}), "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(
        [sys.executable, str(ENTRY), *[str(arg) for arg in args]],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=proc_env,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )
    return CliResult(code=proc.returncode, out=proc.stdout, err=proc.stderr)


@pytest.fixture
def cli(jp_env):
    """Callable that runs the CLI in-process inside the isolated environment."""
    return run_in_process


@pytest.fixture
def cli_subprocess(jp_env):
    """Callable that runs the CLI in a subprocess inside the isolated environment."""

    def _run(*args: str, stdin: str | None = None, env: dict | None = None) -> CliResult:
        return run_subprocess(*args, stdin=stdin, env={**jp_env.env, **(env or {})})

    return _run


@pytest.fixture
def initialised(jp_env, cli) -> JobPilotEnv:
    """An isolated environment where `init` has already run."""
    result = cli("init", "--json")
    assert result.code == 0, result.out + result.err
    return jp_env
