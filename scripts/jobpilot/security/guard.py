"""PreToolUse guard for jobpilot-browser tools (architecture.md section 9, layer 3).

Claude Code runs this hook before every jobpilot-browser MCP tool call. It reads the
hook JSON from stdin and writes a decision to stdout:

* allow: prints nothing and exits 0, so Claude Code's normal permission flow applies
  (the guard never grants a permission the user has not given);
* ask: prints ``{"hookSpecificOutput": {"hookEventName": "PreToolUse",
  "permissionDecision": "ask", "permissionDecisionReason": "JobPilot: <why>"}}`` so the
  human sees a real permission prompt.

Tools are matched by the name suffix after the last ``__``, so any MCP prefix works
(``mcp__plugin_jobpilot_jobpilot-browser__browser_click`` and
``mcp__jobpilot-browser__browser_click`` are both ``browser_click``).

The guard fails closed: unreadable input, an unknown tool or an internal error all give
"ask". ``JOBPILOT_GUARD=off`` disables it and prints a warning on every call.

This file uses only the standard library and no package-relative imports, so it runs
as ``python guard.py`` and also imports as ``jobpilot.security.guard``.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Mapping, TextIO

GUARD_ENV = "JOBPILOT_GUARD"
REASON_PREFIX = "JobPilot: "
MAX_DESCRIPTION_CHARS = 80

ALLOW = "allow"
ASK = "ask"

# Categories decide auditing: everything except READ_ONLY is audited by audit_hook.
READ_ONLY = "read_only"
INPUT = "input"
CLICK = "click"
KEY = "key"
SENSITIVE = "sensitive"
CODE = "code"
UNKNOWN = "unknown"

READ_ONLY_TOOLS = frozenset({
    "browser_snapshot",
    "browser_take_screenshot",
    "browser_navigate",
    "browser_navigate_back",
    "browser_wait_for",
    "browser_tabs",
    "browser_console_messages",
    "browser_network_requests",
})
INPUT_TOOLS = frozenset({"browser_type", "browser_fill_form", "browser_select_option", "browser_hover"})
SENSITIVE_TOOLS = {
    "browser_file_upload": "uploads a file from this computer to the page",
    "browser_drag": "drags an element, which can reorder or submit page content",
    "browser_handle_dialog": "answers a browser dialog, which can confirm an action",
}
CODE_TOOLS = frozenset({"browser_run_code_unsafe", "browser_evaluate"})
CODE_REASON = "runs arbitrary code in the page"

SUBMIT_WORDS = re.compile(
    r"(submit|apply|send|confirm|finish|done|next|continue|proceed|save|review|upload"
    r"|pay|buy|accept|agree)",
    re.IGNORECASE,
)
SAFE_KEYS = frozenset({"Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"})
ENTER_KEYS = frozenset({"enter", "return", "numpadenter"})
# Human-readable description fields first; opaque references (e12, CSS selectors) last.
READABLE_FIELDS = ("element", "text")
REFERENCE_FIELDS = ("ref", "target", "selector")


@dataclass(frozen=True)
class Decision:
    """The guard's verdict for one tool call."""

    decision: str
    category: str
    reason: str = ""
    details: dict = field(default_factory=dict)

    @property
    def asks(self) -> bool:
        return self.decision == ASK


def tool_suffix(tool_name: str) -> str:
    """Return the tool name after the last ``__`` (the bare MCP tool name)."""
    return str(tool_name).rsplit("__", 1)[-1]


def _clean(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


def describe(tool_input: Mapping[str, Any], readable_fields: tuple = READABLE_FIELDS) -> tuple[str, bool]:
    """Return (description, readable) for the element a tool acts on.

    ``readable`` is False when only an opaque reference (such as ``e12``) is given.
    Input tools pass ``("element",)`` because their ``text`` is the typed value.
    """
    readable = [_clean(tool_input.get(key)) for key in readable_fields]
    references = [_clean(tool_input.get(key)) for key in REFERENCE_FIELDS]
    parts = [part for part in (*readable, *references) if part]
    return " | ".join(parts), any(readable)


def short(text: str) -> str:
    text = "".join(ch for ch in text if ch.isprintable())
    if len(text) <= MAX_DESCRIPTION_CHARS:
        return text
    return text[: MAX_DESCRIPTION_CHARS - 3] + "..."


def decide_click(tool_input: Mapping[str, Any]) -> Decision:
    description, readable = describe(tool_input)
    details = {"element": short(description)}
    if not description:
        return Decision(ASK, CLICK, "click on an element with no description; it could be a submit button", details)
    match = SUBMIT_WORDS.search(description)
    if match:
        word = match.group(1).lower()
        why = (f'click on "{short(description)}" looks like a submit, apply or confirm action '
               f"(matched '{word}'). Approve only if you want this exact click now.")
        return Decision(ASK, CLICK, why, details)
    if not readable:
        why = f'click on "{short(description)}" has no readable element description, so it cannot be checked'
        return Decision(ASK, CLICK, why, details)
    return Decision(ALLOW, CLICK, "", details)


def decide_key(tool_input: Mapping[str, Any]) -> Decision:
    key = _clean(tool_input.get("key"))
    details = {"key": short(key)}
    if key in SAFE_KEYS:
        return Decision(ALLOW, KEY, "", details)
    if not key:
        return Decision(ASK, KEY, "key press with no key given", details)
    if key.lower() in ENTER_KEYS:
        return Decision(ASK, KEY, "pressing Enter can submit the form that has focus", details)
    if "+" in key and key != "+":
        return Decision(ASK, KEY, f'key combination "{short(key)}" can trigger page actions', details)
    return Decision(ASK, KEY, f'key "{short(key)}" can activate the focused button or link', details)


def decide_input(tool: str, tool_input: Mapping[str, Any]) -> Decision:
    description, _ = describe(tool_input, ("element",))
    details = {"element": short(description)}
    if tool == "browser_type" and tool_input.get("submit"):
        why = f'typing into "{short(description) or "a field"}" with submit=true presses Enter, which can submit the form'
        return Decision(ASK, INPUT, why, details)
    return Decision(ALLOW, INPUT, "", details)


def decide(tool_name: str, tool_input: Mapping[str, Any] | None) -> Decision:
    """Apply the section 9 decision table to one tool call."""
    tool = tool_suffix(tool_name)
    tool_input = tool_input if isinstance(tool_input, Mapping) else {}
    if tool in READ_ONLY_TOOLS:
        return Decision(ALLOW, READ_ONLY)
    if tool in INPUT_TOOLS:
        return decide_input(tool, tool_input)
    if tool == "browser_click":
        return decide_click(tool_input)
    if tool == "browser_press_key":
        return decide_key(tool_input)
    if tool in SENSITIVE_TOOLS:
        return Decision(ASK, SENSITIVE, f"{tool} {SENSITIVE_TOOLS[tool]}")
    if tool in CODE_TOOLS:
        return Decision(ASK, CODE, f"{tool} {CODE_REASON}")
    return Decision(ASK, UNKNOWN, f"{tool or 'this tool'} is not on JobPilot's list of known browser actions")


def ask_output(reason: str) -> dict:
    """The hook JSON that makes Claude Code show a permission prompt."""
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": ASK,
            "permissionDecisionReason": REASON_PREFIX + reason,
        }
    }


def guard_disabled(env: Mapping[str, str]) -> bool:
    return env.get(GUARD_ENV, "").strip().lower() == "off"


def parse_payload(raw: str) -> tuple[str, dict]:
    """Return (tool_name, tool_input) from the hook JSON; raise ValueError when unusable."""
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("hook input is not a JSON object")
    tool_name = payload.get("tool_name")
    if not isinstance(tool_name, str) or not tool_name.strip():
        raise ValueError("hook input has no tool_name")
    tool_input = payload.get("tool_input", {})
    if tool_input is None:
        tool_input = {}
    if not isinstance(tool_input, dict):
        raise ValueError("tool_input is not a JSON object")
    return tool_name, tool_input


def evaluate(raw: str, env: Mapping[str, str]) -> dict | None:
    """Return the JSON object to print, or None for a quiet allow."""
    if guard_disabled(env):
        warning = (f"WARNING: JobPilot browser guard is OFF ({GUARD_ENV}=off). Browser clicks, "
                   "key presses, uploads and page scripts are not being checked.")
        return {"systemMessage": warning}
    try:
        tool_name, tool_input = parse_payload(raw)
        decision = decide(tool_name, tool_input)
    except Exception as exc:  # noqa: BLE001 - fail closed on anything unexpected
        return ask_output(f"could not read this browser action ({type(exc).__name__}); asking to be safe")
    if decision.asks:
        return ask_output(decision.reason)
    return None


def main(stdin: TextIO | None = None, stdout: TextIO | None = None,
         env: Mapping[str, str] | None = None) -> int:
    """Hook entry point. Always exits 0; the decision travels in the JSON output."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    env = os.environ if env is None else env
    try:
        raw = stdin.read()
    except Exception as exc:  # noqa: BLE001 - unreadable stdin still fails closed
        result = ask_output(f"could not read the hook input ({type(exc).__name__}); asking to be safe")
    else:
        result = evaluate(raw, env)
    if result is not None:
        stdout.write(json.dumps(result, ensure_ascii=True) + "\n")
        if "systemMessage" in result:
            sys.stderr.write(result["systemMessage"] + "\n")
    stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
