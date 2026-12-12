"""Autopilot search criteria, stored as config key ``autopilot``.

The user finalises them once (``autopilot setup``); Autopilot cannot be turned on
before that. Shape::

    {"roles": ["Backend Engineer"], "locations": ["Bengaluru"], "work_mode": "any",
     "min_salary": 2500000, "exclude_companies": ["Acme"], "batch_size": 10,
     "finalized_at": "2026-12-12T10:00:00Z"}
"""

from __future__ import annotations

from typing import Any

WORK_MODES = ("any", "remote", "hybrid", "onsite")
DEFAULT_BATCH_SIZE = 20
MAX_BATCH_SIZE = 50
MAX_LIST_ITEMS = 20
MAX_TEXT_CHARS = 80
LIST_KEYS = ("roles", "locations", "exclude_companies")
# Job boards Autopilot may submit on, named by the user after the terms warning. Criteria
# saved before this key existed have none: company portals only.
BOARDS = ("linkedin", "naukri")
KNOWN_KEYS = frozenset({*LIST_KEYS, "boards", "work_mode", "min_salary", "batch_size", "finalized_at"})


def _whole_number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _list_problem(key: str, value: Any) -> str | None:
    if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS:
        return f"autopilot.{key} must be a list of at most {MAX_LIST_ITEMS} entries"
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > MAX_TEXT_CHARS:
            return f"autopilot.{key} entries must be text of 1-{MAX_TEXT_CHARS} characters"
    return None


def _scalar_problem(key: str, value: Any) -> str | None:
    if key == "work_mode" and value not in WORK_MODES:
        return f"autopilot.work_mode must be one of {', '.join(WORK_MODES)}"
    if key == "min_salary" and value is not None and not (_whole_number(value) and value >= 0):
        return "autopilot.min_salary must be a whole number of 0 or more, or null"
    if key == "batch_size" and not (_whole_number(value) and 1 <= value <= MAX_BATCH_SIZE):
        return f"autopilot.batch_size must be a whole number from 1 to {MAX_BATCH_SIZE}"
    if key == "boards" and not (isinstance(value, list) and all(b in BOARDS for b in value)):
        return f"autopilot.boards must be a list of {', '.join(BOARDS)}"
    if key == "finalized_at" and value is not None and not isinstance(value, str):
        return "autopilot.finalized_at must be a timestamp or null"
    return None


def problem(value: Any) -> str | None:
    """Why ``value`` is not a valid ``autopilot`` config value, or None."""
    if value is None:
        return None
    if not isinstance(value, dict):
        return "autopilot must be an object (set it with 'autopilot setup') or null"
    unknown = sorted(set(value) - KNOWN_KEYS)
    if unknown:
        return f"unknown autopilot key: {unknown[0]}"
    for key, item in value.items():
        found = _list_problem(key, item) if key in LIST_KEYS else _scalar_problem(key, item)
        if found:
            return found
    if not value.get("roles"):
        return "autopilot.roles needs at least one target role"
    return None


def is_finalized(value: Any) -> bool:
    """True when the user has finalised valid criteria."""
    return isinstance(value, dict) and problem(value) is None and bool(value.get("finalized_at"))


def with_boards(value: dict, *, add: list[str] | None = None, remove: list[str] | None = None) -> dict:
    """A copy of ``value`` with boards added and removed, in order, without duplicates."""
    removed = set(remove or [])
    boards = [b for b in dict.fromkeys([*(value.get("boards") or []), *(add or [])]) if b not in removed]
    return {**value, "boards": boards}


def boards_hint(value: Any) -> str | None:
    """One line saying which job boards Autopilot skips and how to add them; None when none."""
    if not is_finalized(value):
        return None
    boards = value.get("boards") or []
    missing = [b for b in BOARDS if b not in boards]
    if not missing:
        return None
    adds = " ".join(f"--add {b}" for b in missing)
    where = "company portals only" if not boards else f"company portals and {', '.join(boards)}"
    return (f"Autopilot applies on {where}; it skips {', '.join(missing)}. After the user accepts "
            f"the board terms warning: 'autopilot boards {adds}'.")


def build(*, roles: list[str], locations: list[str] | None, work_mode: str, min_salary: int | None,
          exclude_companies: list[str] | None, batch_size: int, finalized_at: str,
          boards: list[str] | None = None) -> dict:
    """A new criteria object from CLI values (strings stripped, duplicates dropped)."""
    def clean(items: list[str] | None) -> list[str]:
        return list(dict.fromkeys(item.strip() for item in items or [] if item and item.strip()))

    return {
        "roles": clean(roles),
        "locations": clean(locations),
        "work_mode": work_mode,
        "min_salary": min_salary,
        "exclude_companies": clean(exclude_companies),
        "batch_size": batch_size,
        "boards": list(dict.fromkeys(boards or [])),
        "finalized_at": finalized_at,
    }
