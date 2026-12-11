"""Optional dependencies (architecture.md section 10).

`require("openpyxl")` imports a package. When it is missing and uv is available
(`uv` on PATH, else `python -m uv`), the CLI re-runs itself as
`uv run --no-project --with <pkg> python scripts/jobpilot.py ...` and exits with that
run's exit code. Otherwise it raises MissingDependencyError (exit code 3).

Loop guard: JOBPILOT_UV_WITH lists the packages the current process was started
with. A package already in that list is never re-requested, so the CLI re-executes
at most once per package.

Call `require()` at the start of a handler, before any write or stdin read: a
re-run repeats the whole command.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

from .output import MissingDependencyError

GUARD_ENV = "JOBPILOT_UV_WITH"
ENTRY_SCRIPT = "jobpilot.py"
UV_PROBE_TIMEOUT_SECONDS = 15


def missing_message(pip_name: str) -> str:
    return f"missing optional dependency {pip_name}: run 'pip install {pip_name}' or install uv"


def find_uv() -> list[str] | None:
    """Return the command prefix that runs uv, or None when uv is unavailable."""
    found = shutil.which("uv")
    if found:
        return [found]
    try:
        probe = subprocess.run(
            [sys.executable, "-m", "uv", "--version"],
            capture_output=True,
            timeout=UV_PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return [sys.executable, "-m", "uv"] if probe.returncode == 0 else None


def _guarded_packages() -> list[str]:
    raw = os.environ.get(GUARD_ENV, "")
    return [item for item in raw.split(",") if item]


def _entry_script() -> Path | None:
    """The running jobpilot.py, if this process was started through it."""
    argv0 = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if argv0 is not None and argv0.name == ENTRY_SCRIPT and argv0.exists():
        return argv0.resolve()
    return None


def build_reexec_command(uv: list[str], packages: list[str], script: Path) -> list[str]:
    command = [*uv, "run", "--no-project"]
    for package in packages:
        command += ["--with", package]
    return [*command, "python", str(script), *sys.argv[1:]]


def _reexec(command: list[str], env: dict[str, str]) -> int:
    return subprocess.run(command, env=env, check=False).returncode


def require(name: str, pip_name: str | None = None) -> ModuleType:
    """Import an optional dependency, re-running under uv when it is missing."""
    pip_name = pip_name or name
    try:
        return importlib.import_module(name)
    except ImportError:
        pass
    already = _guarded_packages()
    script = _entry_script()
    uv = None if pip_name in already or script is None else find_uv()
    if uv is None:
        raise MissingDependencyError(missing_message(pip_name))
    packages = [*already, pip_name]
    env = {**os.environ, GUARD_ENV: ",".join(packages)}
    code = _reexec(build_reexec_command(uv, packages, script), env)
    sys.stdout.flush()
    raise SystemExit(code)
