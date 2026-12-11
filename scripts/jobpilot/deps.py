"""Optional dependencies (architecture.md section 10).

`require("openpyxl")` imports a package. When it is missing and uv is available
(`uv` on PATH, else `python -m uv`), the CLI re-runs itself as
`uv run --no-project --no-config --with <pkg> python scripts/jobpilot.py ...` and exits
with that run's exit code. Otherwise it raises MissingDependencyError (exit code 3).

Only the packages in ALLOWED_UV_PACKAGES are ever installed this way. `--no-config`
stops uv from reading a uv.toml or pyproject.toml in the user's project folder (which
could point at another package index).

Executables are found with `which_outside_cwd`: PATH entries that are relative or equal
to the current folder are skipped, so a uv.exe, node.exe or npx.cmd planted in the
project folder is never run (Windows searches the current folder first).

Loop guard: JOBPILOT_UV_WITH lists the packages the current process was started
with. A package already in that list is never re-requested, so the CLI re-executes
at most once per package. Names in it that are not in ALLOWED_UV_PACKAGES are ignored.

Call `require()` at the start of a handler, before any write or stdin read: a
re-run repeats the whole command.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

from .output import MissingDependencyError

GUARD_ENV = "JOBPILOT_UV_WITH"
ALLOWED_UV_PACKAGES = frozenset({"openpyxl", "pdfminer.six", "python-docx"})
DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD"
ENTRY_SCRIPT = "jobpilot.py"
UV_PROBE_TIMEOUT_SECONDS = 15


def missing_message(pip_name: str) -> str:
    return f"missing optional dependency {pip_name}: run 'pip install {pip_name}' or install uv"


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def _executable_names(name: str) -> list[str]:
    if os.name != "nt" or Path(name).suffix:
        return [name]
    extensions = os.environ.get("PATHEXT", DEFAULT_PATHEXT).split(os.pathsep)
    return [name + ext.lower() for ext in extensions if ext]


def which_outside_cwd(name: str, path: str | None = None, cwd: str | None = None) -> str | None:
    """Like shutil.which, but never from the current folder or a relative PATH entry."""
    here = Path(cwd or os.getcwd()).resolve()
    search = os.environ.get("PATH", "") if path is None else path
    for entry in search.split(os.pathsep):
        directory = Path(entry.strip().strip('"'))
        if not entry.strip() or not directory.is_absolute():
            continue
        try:
            directory = directory.resolve()
        except OSError:
            continue
        if _same_path(directory, here):
            continue
        for candidate in _executable_names(name):
            full = directory / candidate
            if full.is_file() and os.access(full, os.X_OK):
                return str(full)
    return None


def find_uv() -> list[str] | None:
    """Return the command prefix that runs uv, or None when uv is unavailable."""
    found = which_outside_cwd("uv")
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
    return [item for item in raw.split(",") if item in ALLOWED_UV_PACKAGES]


def _entry_script() -> Path | None:
    """The running jobpilot.py, if this process was started through it."""
    argv0 = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if argv0 is not None and argv0.name == ENTRY_SCRIPT and argv0.exists():
        return argv0.resolve()
    return None


def build_reexec_command(uv: list[str], packages: list[str], script: Path) -> list[str]:
    command = [*uv, "run", "--no-project", "--no-config"]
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
    allowed = pip_name in ALLOWED_UV_PACKAGES and pip_name not in already
    uv = find_uv() if allowed and script is not None else None
    if uv is None:
        raise MissingDependencyError(missing_message(pip_name))
    packages = [*already, pip_name]
    env = {**os.environ, GUARD_ENV: ",".join(packages)}
    code = _reexec(build_reexec_command(uv, packages, script), env)
    sys.stdout.flush()
    raise SystemExit(code)
