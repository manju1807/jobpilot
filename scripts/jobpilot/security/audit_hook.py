"""PostToolUse hook: audit browser and mail-send actions (architecture.md section 9).

Claude Code runs this after each browser tool call (any server the guard covers) and
each Gmail / Google Workspace send. Every call except the read-only ones (snapshot,
screenshot, tabs, ...) becomes an audit event with actor ``hook``. Navigation is recorded
as scheme, host and path only (no query string or fragment). Typed text is never stored,
only its length and the field names.

The hook must never fail the tool call: it always exits 0, also when JobPilot is not
initialised or the database is locked. Problems go to stderr only.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, TextIO

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from jobpilot.security import guard  # noqa: E402

ACTION_PREFIX = "browser."
MAIL_PREFIX = "mail."
MAX_TARGET_CHARS = 200
MAX_FIELDS = 30


def _text_length(tool_input: Mapping[str, Any]) -> int | None:
    text = tool_input.get("text")
    return len(text) if isinstance(text, str) else None


def _field_names(tool_input: Mapping[str, Any]) -> list[str] | None:
    fields = tool_input.get("fields")
    if not isinstance(fields, list):
        return None
    names = [guard.short(str(item.get("name", ""))) for item in fields if isinstance(item, dict)]
    return names[:MAX_FIELDS]


def _result(tool_response: Any) -> str:
    if isinstance(tool_response, str) and tool_response.strip().lower().startswith("error"):
        return "error"
    if isinstance(tool_response, dict) and tool_response.get("isError"):
        return "error"
    return "ok"


def _action(tool_name: str, category: str) -> str:
    prefix = MAIL_PREFIX if category == guard.SEND else ACTION_PREFIX
    return prefix + guard.canonical_tool(tool_name)


def build_event(payload: Mapping[str, Any], env: Mapping[str, str]) -> dict | None:
    """Return audit.log() keyword arguments, or None when the call is not audited."""
    tool_name = payload.get("tool_name")
    if not isinstance(tool_name, str) or not tool_name:
        return None
    if not guard.in_scope(tool_name, env):
        return None
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    decision = guard.decide(tool_name, tool_input)
    if decision.category == guard.READ_ONLY:
        return None
    guard_off = guard.guard_disabled(env)
    tool = guard.tool_suffix(tool_name)
    details = {
        "tool": tool_name,
        "category": decision.category,
        "guard": "off" if guard_off else ("asked" if decision.asks else "allowed"),
        **decision.details,
        "text_length": _text_length(tool_input),
        "fields": _field_names(tool_input),
    }
    target = (decision.details.get("element") or decision.details.get("key")
              or decision.details.get("url") or tool)
    return {
        "action": _action(tool_name, decision.category),
        "target": str(target)[:MAX_TARGET_CHARS],
        "actor": "hook",
        "approval": "user" if decision.asks and not guard_off else "none",
        "result": _result(payload.get("tool_response")),
        "details": {key: value for key, value in details.items() if value is not None},
    }


def record(payload: Mapping[str, Any], env: Mapping[str, str]) -> int | None:
    """Write the audit event; return its id, or None when nothing was written."""
    event = build_event(payload, env)
    if event is None:
        return None
    from jobpilot import audit, paths

    if not paths.db_path().exists():
        return None
    return audit.log(event.pop("action"), event.pop("target"), **event)


def main(stdin: TextIO | None = None, env: Mapping[str, str] | None = None) -> int:
    """Hook entry point. Always returns 0."""
    stdin = stdin or sys.stdin
    env = os.environ if env is None else env
    try:
        payload = json.loads(stdin.read())
        if isinstance(payload, dict):
            record(payload, env)
    except Exception as exc:  # noqa: BLE001 - auditing must never fail the tool call
        sys.stderr.write(f"JobPilot audit hook skipped: {type(exc).__name__}: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
