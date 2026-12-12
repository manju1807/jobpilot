"""`config get [key]` and `config set key value` for <state dir>/config.json."""

from __future__ import annotations

import json
import re
from typing import Any

from .. import audit, db, paths
from ..autopilot import criteria as autopilot_criteria
from ..cli import group_parser
from ..output import Result, ValidationError

READ_ONLY_KEYS = ("schema_version",)
PATH_KEYS = ("workspace", "extension_path")
CHOICES = {
    "browser_backend": ("playwright", "chrome"),
    "apply_mode": ("plan", "assist"),
    "resume_mode": ("tailor", "fixed"),
    "run_mode": ("safe", "autopilot"),
}
_REGION_RE = re.compile(r"^[a-z][a-z0-9\-]*$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
MIN_THRESHOLD, MAX_THRESHOLD = 1.0, 5.0


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "config", "read or change Jobwise settings")
    get = verbs.add_parser("get", help="show the whole config or one key (dotted keys allowed)")
    get.add_argument("key", nargs="?")
    get.set_defaults(func=cmd_get)
    set_ = verbs.add_parser("set", help="set a key; the value is parsed as JSON when possible")
    set_.add_argument("key")
    set_.add_argument("value")
    set_.set_defaults(func=cmd_set)


def parse_value(raw: str) -> Any:
    """Parse JSON literals (numbers, true/false/null, objects); otherwise keep the string."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


CAP_KEYS = ("daily_caps", "autopilot_caps")


def _check_caps(value: Any, key: str = "daily_caps") -> str | None:
    if not isinstance(value, dict) or not value:
        return f"{key} must be an object such as {{\"naukri\": 10}}"
    for board, cap in value.items():
        if not isinstance(board, str) or not isinstance(cap, int) or isinstance(cap, bool) or cap < 0:
            return f"{key}.{board} must be a whole number of 0 or more"
    return None


def value_problem(key: str, value: Any) -> str | None:
    """Return why ``value`` is invalid for ``key``, or None when it is fine."""
    if key in CHOICES:
        return None if value in CHOICES[key] else f"{key} must be one of {', '.join(CHOICES[key])}"
    if key == "region":
        ok = isinstance(value, str) and _REGION_RE.match(value)
        return None if ok else "region must be a lowercase slug such as global or india"
    if key == "currency":
        ok = isinstance(value, str) and _CURRENCY_RE.match(value)
        return None if ok else "currency must be a 3-letter ISO code such as USD or INR"
    if key == "fit_threshold":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        ok = ok and MIN_THRESHOLD <= value <= MAX_THRESHOLD
        return None if ok else f"fit_threshold must be a number from {MIN_THRESHOLD} to {MAX_THRESHOLD}"
    if key in CAP_KEYS:
        return _check_caps(value, key)
    if key in PATH_KEYS:
        ok = value is None or (isinstance(value, str) and value.strip())
        return None if ok else f"{key} must be a folder path or null"
    if key == "fixed_resume_id":
        ok = value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 1)
        return None if ok else "fixed_resume_id must be a resume id (1 or more) or null"
    if key == "autopilot":
        return autopilot_criteria.problem(value)
    if key == "session_note":
        return None if isinstance(value, bool) else "session_note must be true or false"
    if key == "schema_version":
        return None
    return f"unknown config key: {key}"


def config_problems(config: dict) -> list[str]:
    """Every invalid value in a loaded config (unknown keys included)."""
    return [p for key, value in config.items() if (p := value_problem(key, value))]


def cmd_get(args) -> Any:
    config = paths.load_config()
    if not args.key:
        return config
    head, _, rest = args.key.partition(".")
    if head not in config:
        raise ValidationError(f"unknown config key: {args.key}")
    value = config[head]
    if rest:
        if not isinstance(value, dict) or rest not in value:
            raise ValidationError(f"unknown config key: {args.key}")
        value = value[rest]
    return Result(data={args.key: value}, text=json.dumps(value) if not isinstance(value, str) else value)


def _fixed_mode_problem(config: dict) -> str | None:
    """`resume_mode` fixed needs a registered `fixed_resume_id`."""
    if config.get("resume_mode") != "fixed":
        return None
    resume_id = config.get("fixed_resume_id")
    if resume_id is None:
        return "resume_mode fixed needs a resume: run 'resume use <id>' instead"
    if paths.db_path().exists() and db.get("resumes", resume_id) is None:
        return f"resume {resume_id} not found: see 'resume list'"
    return None


def _autopilot_mode_problem(config: dict) -> str | None:
    """`run_mode` autopilot needs criteria the user finalised."""
    if config.get("run_mode") != "autopilot" or autopilot_criteria.is_finalized(config.get("autopilot")):
        return None
    return "run_mode autopilot needs finalised criteria: run /jobwise:autopilot (or 'autopilot setup') first"


def cmd_set(args) -> Result:
    head, _, rest = args.key.partition(".")
    if head in READ_ONLY_KEYS:
        raise ValidationError(f"{head} is managed by Jobwise and cannot be set")
    config = paths.load_config()
    value = parse_value(args.value)
    if rest:
        if head not in CAP_KEYS:
            raise ValidationError(f"unknown config key: {args.key}")
        new_value = {**config[head], rest: value}
    elif head in PATH_KEYS and isinstance(value, str) and value.strip():
        new_value = str(paths.expand(value))
    else:
        new_value = value
    candidate = {**config, head: new_value}
    problem = (value_problem(head, new_value) or _fixed_mode_problem(candidate)
               or _autopilot_mode_problem(candidate))
    if problem:
        raise ValidationError(problem)
    old_value = config.get(head)
    updated = {**paths.read_config_file(), head: new_value}
    paths.save_config(updated)
    if head == "run_mode" and new_value == "safe" and old_value != "safe":
        from .autopilot import end_open_batch  # safe mode ends a running Autopilot batch

        end_open_batch()
    if paths.db_path().exists():
        audit.log("config.set", head, details={"old": old_value, "new": new_value})
    return Result(data={head: new_value}, text=f"{args.key} = {json.dumps(new_value)}")
