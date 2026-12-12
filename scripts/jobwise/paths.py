"""Workspace and state-dir resolution (architecture.md section 4).

Workspace order: --workspace flag, JOBWISE_HOME, `workspace` in the state dir's
config.json, then ~/Jobwise. State dir order: JOBWISE_STATE, then ~/.jobwise.
Paths are never hard-coded to a particular user's home folder.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from .fsutil import write_json_atomic
from .output import ValidationError

WORKSPACE_ENV = "JOBWISE_HOME"
STATE_ENV = "JOBWISE_STATE"
DEFAULT_WORKSPACE_NAME = "Jobwise"
DEFAULT_STATE_NAME = ".jobwise"
DB_FILENAME = "jobwise.db"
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
    "backups",
    "letters",
    "watchlist.json",
)

# State-dir items created by Jobwise (removed by delete-all --include-state).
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
    # Used while run_mode is autopilot: each board gets the higher of this and daily_caps.
    "autopilot_caps": {"naukri": 25, "linkedin": 15, "ats": 40},
    "fit_threshold": 4.0,
    "apply_mode": "plan",
    "resume_mode": "tailor",
    "fixed_resume_id": None,
    "session_note": True,
    # Run mode: "safe" (every submit is the user's) or "autopilot" (one approval per batch).
    "run_mode": "safe",
    "autopilot": None,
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
    """Return the state dir: JOBWISE_STATE, else ~/.jobwise."""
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
    return write_json_atomic(config_path(), config)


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
