"""Workspace and state-dir resolution (architecture.md section 4).

Workspace order: --workspace flag, JOBPILOT_HOME, `workspace` in the state dir's
config.json, then ~/JobPilot. State dir order: JOBPILOT_STATE, then ~/.jobpilot.
Paths are never hard-coded to a particular user's home folder.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .output import ValidationError

WORKSPACE_ENV = "JOBPILOT_HOME"
STATE_ENV = "JOBPILOT_STATE"
DEFAULT_WORKSPACE_NAME = "JobPilot"
DEFAULT_STATE_NAME = ".jobpilot"
DB_FILENAME = "jobpilot.db"
CONFIG_FILENAME = "config.json"

# Workspace folders from section 4, relative to the workspace root.
WORKSPACE_DIRS = (
    "profile",
    "resumes/original",
    "resumes/tailored",
    "jobs",
    "applications",
    "contacts",
    "reports",
    "audit",
)

# Workspace items that hold user data (removed by delete-all).
WORKSPACE_DATA_ITEMS = (
    DB_FILENAME,
    DB_FILENAME + "-wal",
    DB_FILENAME + "-shm",
    DB_FILENAME + "-journal",
    "profile",
    "resumes",
    "jobs",
    "applications",
    "contacts",
    "reports",
    "audit",
    "exports",
)

# State-dir items created by JobPilot (removed by delete-all --include-state).
STATE_DATA_ITEMS = (
    CONFIG_FILENAME,
    "browser-profile",
    "extension",
    "playwright.json",
    "daily-caps.json",
)

CONFIG_DEFAULTS: dict[str, Any] = {
    "workspace": None,
    "region": "global",
    "currency": "USD",
    "extension_path": None,
    "browser_backend": "playwright",
    "daily_caps": {"naukri": 10, "linkedin": 5, "ats": 15},
    "fit_threshold": 4.0,
    "apply_mode": "plan",
    "schema_version": None,
}

_workspace_override: Path | None = None


def expand(value: str | os.PathLike) -> Path:
    """Expand ~ and environment variables, returning an absolute path."""
    text = os.path.expandvars(os.path.expanduser(str(value)))
    return Path(text).resolve()


def set_workspace_override(value: str | os.PathLike | None) -> None:
    """Set (or clear with None) the --workspace flag value for this process."""
    global _workspace_override
    _workspace_override = expand(value) if value else None


def state_dir() -> Path:
    """Return the state dir: JOBPILOT_STATE, else ~/.jobpilot."""
    env = os.environ.get(STATE_ENV, "").strip()
    if env:
        return expand(env)
    return Path.home() / DEFAULT_STATE_NAME


def config_path() -> Path:
    return state_dir() / CONFIG_FILENAME


def read_config_file() -> dict[str, Any]:
    """Return the raw config.json contents ({} when the file is missing)."""
    path = config_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValidationError(f"{path} must contain a JSON object")
    return data


def load_config() -> dict[str, Any]:
    """Return config.json merged over the defaults (a new dict)."""
    merged = copy.deepcopy(CONFIG_DEFAULTS)
    merged.update(read_config_file())
    return merged


def save_config(config: dict[str, Any]) -> Path:
    """Atomically write config.json in the state dir and return its path."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(config, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def workspace_source() -> str:
    """Name the rule that decides the workspace: flag, env, config or default."""
    if _workspace_override is not None:
        return "flag"
    if os.environ.get(WORKSPACE_ENV, "").strip():
        return "env"
    if read_config_file().get("workspace"):
        return "config"
    return "default"


def workspace_dir(override: str | os.PathLike | None = None) -> Path:
    """Resolve the workspace in the documented order."""
    if override:
        return expand(override)
    if _workspace_override is not None:
        return _workspace_override
    env = os.environ.get(WORKSPACE_ENV, "").strip()
    if env:
        return expand(env)
    configured = read_config_file().get("workspace")
    if configured:
        return expand(configured)
    return Path.home() / DEFAULT_WORKSPACE_NAME


def db_path(workspace: str | os.PathLike | None = None) -> Path:
    return workspace_dir(workspace) / DB_FILENAME


def audit_log_path(workspace: str | os.PathLike | None = None) -> Path:
    return workspace_dir(workspace) / "audit" / "audit.jsonl"


def plugin_root() -> Path:
    """Return the plugin root (the folder that holds scripts/, schemas/, references/)."""
    return Path(__file__).resolve().parent.parent.parent
