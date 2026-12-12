"""PreToolUse guard for browser and mail-send tools (architecture.md section 9, layer 3).

Claude Code runs this hook before every browser MCP tool call (jobwise-browser and other
Playwright, Chrome, Puppeteer or browser servers) and before Gmail / Google Workspace send
tools. It reads the hook JSON from stdin and always writes one JSON object to stdout:

* allow: ``{}`` - no decision, so Claude Code's normal permission flow applies (the guard
  never grants a permission the user has not given). The runner treats anything that is
  not a JSON object as a failure and asks, so an empty or garbled output never allows.
* ask: ``{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision":
  "ask", "permissionDecisionReason": "Jobwise: <why>"}}`` so the human sees a real
  permission prompt.
* deny: the same shape with ``"permissionDecision": "deny"``, for typing into a password,
  passcode, one-time code, PIN, CVV or card-number field. Jobwise never types those
  (references/safety.md rule 1); the reason tells the user to type it themselves.

Tools are matched by the name after the last ``__`` with a ``browser_`` or ``puppeteer_``
prefix removed, so the same rules apply whatever the MCP server prefix is
(``mcp__plugin_jobwise_jobwise-browser__browser_click``, ``mcp__chrome-devtools__click``
and ``mcp__puppeteer__puppeteer_click`` are all ``click``).

Element descriptions are normalised before matching (NFKC, format and zero-width characters
removed, whitespace collapsed, casefolded, accents removed). Hidden characters, text with
no Latin letters and Latin text mixed with look-alike letters from other scripts all ask.

Scope: calls to Jobwise's own ``jobwise-browser`` and email sends are always checked.
Calls to other browser MCP servers are checked only while a Jobwise apply session is
active (``jobwise browser session start``, which writes ``<state>/apply-session.json``
with an expiry), so the user's unrelated browser work is not interrupted.
``JOBWISE_GUARD_SCOPE=all`` checks every browser call at all times.

The guard fails closed: unreadable input, an unknown tool or an internal error all give
"ask". ``JOBWISE_GUARD=off`` disables it and prints a warning on every call.

Autopilot: while the user's approved Autopilot batch is running, a few prompts for that
batch's company portal are skipped (submit-flow clicks, checkbox and radio answers, the
item's resume upload, the autofill shortcut); see ``autopilot_gate``. Denials never change.

This file uses only the standard library and its sibling ``autopilot_gate``, so it runs
as ``python guard.py`` and also imports as ``jobwise.security.guard``.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, TextIO
from urllib.parse import unquote_plus, urlsplit

try:  # imported as jobwise.security.guard
    from . import autopilot_gate
except ImportError:  # run as a script (python guard.py): this file's folder is on sys.path
    import autopilot_gate  # type: ignore[no-redef]

GUARD_ENV = "JOBWISE_GUARD"
SCOPE_ENV = "JOBWISE_GUARD_SCOPE"
STATE_ENV = "JOBWISE_STATE"
DEFAULT_STATE_NAME = ".jobwise"
APPLY_SESSION_FILE = "apply-session.json"
OWN_BROWSER_RE = re.compile(r"jobwise[-_]browser", re.IGNORECASE)
REASON_PREFIX = "Jobwise: "
MAX_DESCRIPTION_CHARS = 80
MAX_URL_DETAIL_CHARS = 200
MAX_QUERY_CHARS = 200

ALLOW = "allow"
ASK = "ask"
DENY = "deny"

# Categories decide auditing: everything except READ_ONLY is audited by audit_hook.
READ_ONLY = "read_only"
NAVIGATE = "navigate"
INPUT = "input"
CLICK = "click"
KEY = "key"
SENSITIVE = "sensitive"
CODE = "code"
SEND = "send"
UNKNOWN = "unknown"

TOOL_PREFIXES = ("browser_", "puppeteer_")
READ_ONLY_TOOLS = frozenset({
    "snapshot", "take_snapshot", "take_screenshot", "screenshot", "navigate_back", "wait_for",
    "tabs", "console_messages", "network_requests", "network_request", "find", "read_page",
    "get_page_text", "list_pages", "list_console_messages", "get_console_message",
    "list_network_requests", "get_network_request", "read_console_messages",
    "read_network_requests", "tabs_context", "tabs_context_mcp", "list_connected_browsers",
    # Harmless window and display controls (seen in @playwright/mcp 0.0.87's tool list).
    "close", "resize", "emulate_media",
})
NAVIGATE_TOOLS = frozenset({"navigate", "navigate_page", "new_page"})
HISTORY_MOVES = frozenset({"back", "forward", "reload"})
SAFE_SCHEMES = frozenset({"http", "https"})
BLANK_PAGES = frozenset({"about:blank"})
TYPE_TOOLS = frozenset({"type", "type_text", "fill"})
FILL_FORM_TOOLS = frozenset({"fill_form"})
SELECT_TOOLS = frozenset({"select_option", "select", "form_input"})
HOVER_TOOLS = frozenset({"hover"})
INPUT_TOOLS = TYPE_TOOLS | FILL_FORM_TOOLS | SELECT_TOOLS | HOVER_TOOLS
SENSITIVE_TOOLS = {
    "file_upload": "uploads a file from this computer to the page",
    "upload_file": "uploads a file from this computer to the page",
    "upload_image": "uploads an image to the page",
    "drag": "drags an element, which can reorder or submit page content",
    "drop": "drops content on the page, which can upload or submit it",
    "handle_dialog": "answers a browser dialog, which can confirm an action",
}
UPLOAD_TOOLS = frozenset({"file_upload", "upload_file"})
CODE_TOOLS = frozenset({"run_code_unsafe", "evaluate", "evaluate_script", "javascript_tool"})
CODE_REASON = "runs arbitrary code in the page"
COMPUTER_TOOL = "computer"
COMPUTER_READ_ONLY = frozenset({"screenshot", "zoom", "wait", "scroll", "scroll_to"})
SEND_REASON = "sends an email on your behalf. Approve only if you have read this exact message"

# Same expression as the mail-send matcher in hooks/hooks.json: tools whose name ends in a
# send/reply/forward verb on a Gmail or Google Workspace server, or on a claude.ai
# connector (those servers are named by a UUID, for example the Gmail connector).
MAIL_SEND_RE = re.compile(
    r"^mcp__(.*([Gg]mail|[Gg]oogle[-_]?[Ww]orkspace).*"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}__)"
    r"(send_message|send_email|send_draft|send_gmail_message|reply|reply_all|forward)$"
)

SUBMIT_TERMS = (
    "submit", "apply", "send", "confirm", "finish", "done", "next", "continue", "proceed",
    "save", "review", "upload", "pay", "buy", "accept", "agree", "register", r"sign[\s_-]?up",
    "enrol", "complete", r"place[\s_-]?order", "request", "publish", "share", "interested",
    r"i'?m interested", "verify", "withdraw", "connect", "invite", "message", "follow",
    r"easy[\s_-]?apply", r"quick[\s_-]?apply", r"(?:1|one)[\s_-]?click",
    # Common labels in other Latin-script languages (German, French, Spanish, Portuguese).
    "bewerb", "absenden", "einreichen", "bestatig", "weiter", "postuler", "envoyer",
    "soumettre", "valider", "enviar", "postular", "solicitar", "aplicar", "candidatar", "inscri",
)
# Short words that would match inside harmless words ("book", "posted"), so whole words only.
SUBMIT_WHOLE_WORDS = ("ok", "okay", "yes", "post")
SUBMIT_WORDS = re.compile(
    "(" + "|".join(SUBMIT_TERMS) + ")"
    + r"|(?<![a-z0-9])(" + "|".join(SUBMIT_WHOLE_WORDS) + r")(?![a-z0-9])"
)
CONSENT_WORDS = re.compile(r"(agree|accept|terms|consent|share my profile|subscribe)")
# Secret fields are denied outright: Jobwise never types a password or code (safety rule 1).
SECRET_FIELD_WORDS = re.compile(
    r"(?<![a-z0-9])(password|passwd|passcode|passphrase|otp|one[\s_-]?time|pin|cvv|cvc"
    r"|card[\s_-]?number|security[\s_-]?code|verification[\s_-]?code)(?![a-z0-9])"
)
SECRET_FIELD_REASON = ("password, one-time code, PIN or card field. Jobwise never types these; "
                       "type it yourself in the browser")
# ID numbers still ask: the user may approve typing them.
ID_FIELD_WORDS = re.compile(r"(?<![a-z0-9])(ssn|aadhaar|aadhar|pan)(?![a-z0-9])")
CREDENTIAL_REASON = "credential or ID field: the user must type this"
CHOICE_FIELD_TYPES = frozenset({"checkbox", "radio"})
ZERO_WIDTH = frozenset("­͏ᅟᅠ᠎​‌‍⁠ㅤ﻿ﾠ")
HIDDEN_CATEGORIES = frozenset({"Cf", "Cc", "Co", "Cn", "Cs"})

SAFE_KEYS = frozenset({"Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"})
ENTER_KEYS = frozenset({"enter", "return", "numpadenter"})
# Human-readable description fields first; opaque references (e12, CSS selectors) last.
READABLE_FIELDS = ("element", "text")
REFERENCE_FIELDS = ("ref", "target", "selector", "uid")


@dataclass(frozen=True)
class Decision:
    """The guard's verdict for one tool call."""

    decision: str
    category: str
    reason: str = ""
    details: dict = field(default_factory=dict)
    # For prompts an approved Autopilot batch may skip: {"kind", "label", "submit_word"}.
    # Kept out of ``details`` so it never reaches the audit log.
    gate: dict = field(default_factory=dict)

    @property
    def asks(self) -> bool:
        return self.decision == ASK

    @property
    def denies(self) -> bool:
        return self.decision == DENY


def tool_suffix(tool_name: str) -> str:
    """Return the tool name after the last ``__`` (the bare MCP tool name)."""
    return str(tool_name).rsplit("__", 1)[-1]


def canonical_tool(tool_name: str) -> str:
    """The bare tool name without a ``browser_`` or ``puppeteer_`` prefix."""
    bare = tool_suffix(tool_name)
    for prefix in TOOL_PREFIXES:
        if bare.startswith(prefix):
            return bare[len(prefix):]
    return bare


def is_mail_send(tool_name: str) -> bool:
    return bool(MAIL_SEND_RE.match(str(tool_name)))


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


def readable_label(tool_input: Mapping[str, Any], readable_fields: tuple = READABLE_FIELDS) -> str:
    """Only the human-readable fields, without opaque references such as ``e12``."""
    return " ".join(part for part in (_clean(tool_input.get(key)) for key in readable_fields) if part)


def short(text: str) -> str:
    text = "".join(ch for ch in text if ch.isprintable())
    if len(text) <= MAX_DESCRIPTION_CHARS:
        return text
    return text[: MAX_DESCRIPTION_CHARS - 3] + "..."


# ------------------------------------------------------------------ normalisation


def normalise(text: str) -> tuple[str, bool]:
    """Return (matching text, had_hidden_characters).

    NFKC folds fullwidth and compatibility forms; format, control and zero-width
    characters are removed (and reported); whitespace is collapsed; the result is
    casefolded and accents are removed, so "Ａｐｐｌｙ" and "App​ly" both become "apply".
    """
    kept, hidden = [], False
    for ch in unicodedata.normalize("NFKC", str(text)):
        if ch.isspace():
            kept.append(" ")
        elif ch in ZERO_WIDTH or unicodedata.category(ch) in HIDDEN_CATEGORIES:
            hidden = True
        else:
            kept.append(ch)
    folded = " ".join("".join(kept).split()).casefold()
    decomposed = unicodedata.normalize("NFKD", folded)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)), hidden


def script_problem(text: str) -> str:
    """Why normalised ``text`` cannot be checked by the English/Latin word lists, or ""."""
    letters = [ch for ch in text if ch.isalpha()]
    if not any(ch.isascii() for ch in letters):
        return "has no Latin letters, so Jobwise cannot tell whether it submits"
    for ch in letters:
        if not ch.isascii() and not unicodedata.name(ch, "").startswith("LATIN"):
            return "mixes Latin letters with look-alike letters from another script"
    return ""


def unreadable_reason(description: str) -> str:
    """Why an element description cannot be trusted, or "" when it can be checked."""
    text, hidden = normalise(description)
    if hidden:
        return "contains hidden formatting or zero-width characters"
    return script_problem(text)


def submit_word(text: str) -> str:
    """The submit-like word in ``text`` (any case or script form), or ""."""
    match = SUBMIT_WORDS.search(normalise(text)[0])
    return (match.group(1) or match.group(2)) if match else ""


def _field_word(pattern: re.Pattern, texts: tuple[str, ...]) -> str:
    for text in texts:
        match = pattern.search(normalise(text)[0])
        if match:
            return match.group(1)
    return ""


def secret_field_word(*texts: str) -> str:
    """The password, OTP, PIN or card word in a field label or type, or ""."""
    return _field_word(SECRET_FIELD_WORDS, texts)


def credential_word(*texts: str) -> str:
    """Any credential or ID word (secret fields included), or ""."""
    return secret_field_word(*texts) or _field_word(ID_FIELD_WORDS, texts)


def secret_field_denial(label: str, category: str = INPUT, details: dict | None = None) -> Decision:
    return Decision(DENY, category, f'"{label}" is a {SECRET_FIELD_REASON}', details or {})


# ---------------------------------------------------------------------- decisions


def decide_click(tool_input: Mapping[str, Any]) -> Decision:
    description, readable = describe(tool_input)
    details = {"element": short(description)}
    if not description:
        return Decision(ASK, CLICK, "click on an element with no description; it could be a submit button", details)
    problem = unreadable_reason(readable_label(tool_input) or description)
    if problem:
        return Decision(ASK, CLICK, f'click on "{short(description)}": the label {problem}', details)
    word = submit_word(description)
    if word:
        why = (f'click on "{short(description)}" looks like a submit, apply or confirm action '
               f"(matched '{word}'). Approve only if you want this exact click now.")
        label = readable_label(tool_input)
        gate = {"kind": autopilot_gate.KIND_SUBMIT_CLICK, "label": normalise(label)[0]} if label else {}
        return Decision(ASK, CLICK, why, details, gate)
    if not readable:
        why = f'click on "{short(description)}" has no readable element description, so it cannot be checked'
        return Decision(ASK, CLICK, why, details)
    return Decision(ALLOW, CLICK, "", details)


def decide_key(tool_input: Mapping[str, Any], category: str = KEY) -> Decision:
    key = _clean(tool_input.get("key"))
    details = {"key": short(key)}
    if key in SAFE_KEYS:
        return Decision(ALLOW, category, "", details)
    if not key:
        return Decision(ASK, category, "key press with no key given", details)
    if key.lower() in ENTER_KEYS:
        return Decision(ASK, category, "pressing Enter can submit the form that has focus", details)
    if "+" in key and key != "+":
        why = f'key combination "{short(key)}" can trigger page actions'
        return Decision(ASK, category, why, details, {"kind": autopilot_gate.KIND_KEY_COMBO})
    return Decision(ASK, category, f'key "{short(key)}" can activate the focused button or link', details)


def _typed_text(tool_input: Mapping[str, Any]) -> str:
    for key in ("text", "value"):
        if isinstance(tool_input.get(key), str):
            return tool_input[key]
    return ""


def decide_type(tool_input: Mapping[str, Any]) -> Decision:
    description, _ = describe(tool_input, ("element",))
    details = {"element": short(description)}
    label = short(description) or "a field"
    if secret_field_word(description):
        return secret_field_denial(label, INPUT, details)
    if credential_word(description):
        return Decision(ASK, INPUT, f'"{label}" is a {CREDENTIAL_REASON}', details)
    if tool_input.get("submit") or tool_input.get("submitKey"):
        why = f'typing into "{label}" with submit=true presses Enter, which can submit the form'
        return Decision(ASK, INPUT, why, details)
    if re.search(r"[\r\n]", _typed_text(tool_input)):
        why = f'the text typed into "{label}" contains a line break, which can press Enter and submit the form'
        return Decision(ASK, INPUT, why, details)
    return Decision(ALLOW, INPUT, "", details)


def _field_problem(item: Any) -> tuple[str, bool]:
    """Why one fill_form field needs the user's approval ("" when it does not), and whether
    the problem is only that it is a readable checkbox or radio field."""
    if not isinstance(item, Mapping):
        return "a form field could not be read", False
    name = _clean(item.get("name")) or _clean(item.get("element"))
    kind = _clean(item.get("type"))
    if not name:
        return "a form field has no name, so it cannot be checked", False
    if credential_word(name, kind):
        return f'"{short(name)}" is a {CREDENTIAL_REASON}', False
    problem = unreadable_reason(name)
    if normalise(kind)[0] in CHOICE_FIELD_TYPES:
        return f'"{short(name)}" is a {kind} field, which can give consent or change an answer', not problem
    if problem:
        return f'the field name "{short(name)}" {problem}', False
    text = normalise(f"{name} {kind}")[0]
    if submit_word(text) or CONSENT_WORDS.search(text):
        return f'"{short(name)}" looks like a submit or consent control', False
    return "", False


def _secret_field_name(item: Any) -> str:
    """The name of a fill_form field that is a password, OTP, PIN or card field, or ""."""
    if not isinstance(item, Mapping):
        return ""
    name = _clean(item.get("name")) or _clean(item.get("element"))
    return (short(name) or "a field") if secret_field_word(name, _clean(item.get("type"))) else ""


def decide_fill_form(tool_input: Mapping[str, Any]) -> Decision:
    fields = tool_input.get("fields", tool_input.get("elements"))
    if not isinstance(fields, list) or not fields:
        return Decision(ASK, INPUT, "form fill with no readable list of fields")
    names = [short(_clean(f.get("name")) or _clean(f.get("element"))) for f in fields if isinstance(f, Mapping)]
    details = {"element": short(", ".join(name for name in names if name))}
    for item in fields:
        secret = _secret_field_name(item)
        if secret:
            return secret_field_denial(secret, INPUT, details)
    problems = [(item, *_field_problem(item)) for item in fields]
    problems = [(item, why, choice) for item, why, choice in problems if why]
    if not problems:
        return Decision(ALLOW, INPUT, "", details)
    first = f"form fill: {problems[0][1]}"
    if not all(choice for _, _, choice in problems):
        hard = next(why for _, why, choice in problems if not choice)
        return Decision(ASK, INPUT, f"form fill: {hard}", details)
    labels = [normalise(_clean(i.get("name")) or _clean(i.get("element")))[0] for i, _, _ in problems]
    return Decision(ASK, INPUT, first, details, {"kind": autopilot_gate.KIND_CHOICE_FIELD, "labels": labels})


def decide_select(tool_input: Mapping[str, Any]) -> Decision:
    description, readable = describe(tool_input, ("element",))
    details = {"element": short(description)}
    if not readable:
        return Decision(ASK, INPUT, "choosing an option in a field with no readable description", details)
    if secret_field_word(description):
        return secret_field_denial(short(description), INPUT, details)
    if credential_word(description):
        return Decision(ASK, INPUT, f'"{short(description)}" is a {CREDENTIAL_REASON}', details)
    problem = unreadable_reason(readable_label(tool_input, ("element",)))
    if problem:
        return Decision(ASK, INPUT, f'the field "{short(description)}" {problem}', details)
    return Decision(ALLOW, INPUT, "", details)


def url_detail(url: str) -> str:
    """Host and path only (no query, fragment or credentials), for the audit trail."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if not parts.scheme:
        return ""
    host = parts.hostname or ""
    return f"{parts.scheme}://{host}{parts.path}"[:MAX_URL_DETAIL_CHARS]


def _navigate_problem(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return "the URL could not be read"
    if parts.scheme.lower() not in SAFE_SCHEMES:
        return f'"{short(url)}" is not an http or https page'
    if len(parts.query) > MAX_QUERY_CHARS:
        return f"the URL has a {len(parts.query)}-character query string, which can carry your data to the site"
    route = unquote_plus(f"{parts.path} {parts.query} {parts.fragment}")
    word = submit_word(route.replace("/", " "))
    if word:
        return f"the URL path looks like a submit or apply step (matched '{word}')"
    return ""


def decide_navigate(tool_input: Mapping[str, Any]) -> Decision:
    url = tool_input.get("url")
    url = url.strip() if isinstance(url, str) else ""
    if not url:
        if tool_input.get("type") in HISTORY_MOVES:
            return Decision(ALLOW, NAVIGATE, "", {"url": str(tool_input["type"])})
        return Decision(ASK, NAVIGATE, "navigation with no URL given")
    details = {"url": url_detail(url)}
    if url.lower() in BLANK_PAGES:
        return Decision(ALLOW, NAVIGATE, "", details)
    problem = _navigate_problem(url)
    if problem:
        return Decision(ASK, NAVIGATE, f"opening a page: {problem}", details)
    return Decision(ALLOW, NAVIGATE, "", details)


def decide_computer(tool_input: Mapping[str, Any]) -> Decision:
    """Claude in Chrome / built-in browser ``computer`` tool: one tool, many actions."""
    action = _clean(tool_input.get("action"))
    if action in COMPUTER_READ_ONLY:
        return Decision(ALLOW, READ_ONLY)
    if action == "hover":
        return Decision(ALLOW, INPUT, "", {"element": "hover"})
    if action == "key":
        return decide_key({"key": tool_input.get("text")})
    if action == "type":
        return decide_type({"text": tool_input.get("text")})
    why = f'computer action "{short(action) or "unknown"}" targets a screen position or ref that cannot be checked'
    return Decision(ASK, CLICK, why, {"element": short(action)})


def decide_browser(tool: str, tool_input: Mapping[str, Any]) -> Decision | None:
    """Decide for an action tool; None when ``tool`` is not one of them."""
    deciders = {
        **dict.fromkeys(NAVIGATE_TOOLS, decide_navigate),
        **dict.fromkeys(TYPE_TOOLS, decide_type),
        **dict.fromkeys(FILL_FORM_TOOLS, decide_fill_form),
        **dict.fromkeys(SELECT_TOOLS, decide_select),
        "click": decide_click,
        "press_key": decide_key,
        COMPUTER_TOOL: decide_computer,
    }
    decider = deciders.get(tool)
    return decider(tool_input) if decider else None


def decide(tool_name: str, tool_input: Mapping[str, Any] | None) -> Decision:
    """Apply the section 9 decision table to one tool call."""
    bare = tool_suffix(tool_name)
    tool = canonical_tool(tool_name)
    tool_input = tool_input if isinstance(tool_input, Mapping) else {}
    if is_mail_send(tool_name):
        return Decision(ASK, SEND, f"{bare} {SEND_REASON}", {"element": bare})
    if tool in READ_ONLY_TOOLS:
        return Decision(ALLOW, READ_ONLY)
    if tool in HOVER_TOOLS:
        return Decision(ALLOW, INPUT, "", {"element": short(describe(tool_input, ("element",))[0])})
    decision = decide_browser(tool, tool_input)
    if decision is not None:
        return decision
    if tool in SENSITIVE_TOOLS:
        gate = {"kind": autopilot_gate.KIND_UPLOAD} if tool in UPLOAD_TOOLS else {}
        return Decision(ASK, SENSITIVE, f"{bare} {SENSITIVE_TOOLS[tool]}", {}, gate)
    if tool in CODE_TOOLS:
        return Decision(ASK, CODE, f"{bare} {CODE_REASON}")
    return Decision(ASK, UNKNOWN, f"{bare or 'this tool'} is not on Jobwise's list of known browser actions")


# ------------------------------------------------------------------- hook plumbing


def ask_output(reason: str) -> dict:
    """The hook JSON that makes Claude Code show a permission prompt."""
    return decision_output(ASK, reason)


def deny_output(reason: str) -> dict:
    """The hook JSON that makes Claude Code refuse the tool call."""
    return decision_output(DENY, reason)


def decision_output(decision: str, reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": REASON_PREFIX + reason,
        }
    }


def state_dir(env: Mapping[str, str]) -> Path:
    """Same rule as jobwise.paths.state_dir, without importing the package."""
    value = env.get(STATE_ENV, "").strip()
    return Path(os.path.expandvars(value)).expanduser() if value else Path.home() / DEFAULT_STATE_NAME


def apply_session_active(env: Mapping[str, str], now: datetime | None = None) -> bool:
    """True while <state>/apply-session.json holds an expiry in the future."""
    try:
        data = json.loads((state_dir(env) / APPLY_SESSION_FILE).read_text(encoding="utf-8"))
        expires = datetime.fromisoformat(str(data["expires_at"]))
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires > (now or datetime.now(timezone.utc))


def in_scope(tool_name: str, env: Mapping[str, str]) -> bool:
    """Whether this call is one Jobwise checks (see the module docstring)."""
    name = str(tool_name)
    if not name.startswith("mcp__") or is_mail_send(name) or OWN_BROWSER_RE.search(name):
        return True  # unknown shapes fail closed; own browser and mail are always checked
    if env.get(SCOPE_ENV, "").strip().lower() == "all":
        return True
    return apply_session_active(env)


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


def evaluate(raw: str, env: Mapping[str, str]) -> dict:
    """Return the JSON object to print: ``{}`` for allow, the ask or deny JSON otherwise."""
    if guard_disabled(env):
        warning = (f"WARNING: Jobwise browser guard is OFF ({GUARD_ENV}=off). Browser clicks, "
                   "key presses, uploads, page scripts and email sends are not being checked.")
        return {"systemMessage": warning}
    try:
        tool_name, tool_input = parse_payload(raw)
        if not in_scope(tool_name, env):
            return {}
        decision = decide(tool_name, tool_input)
    except Exception as exc:  # noqa: BLE001 - fail closed on anything unexpected
        return ask_output(f"could not read this browser action ({type(exc).__name__}); asking to be safe")
    if decision.denies:
        return deny_output(decision.reason)
    if decision.asks and not autopilot_skips(decision, tool_input, env):
        return ask_output(decision.reason)
    return {}


def autopilot_skips(decision: Decision, tool_input: Mapping[str, Any], env: Mapping[str, str]) -> bool:
    """True when an approved Autopilot batch covers this prompt (see autopilot_gate)."""
    try:
        return autopilot_gate.permits(decision.gate.get("kind", ""), decision.gate, tool_input, env)
    except Exception:  # noqa: BLE001 - any problem keeps the prompt
        return False


def main(stdin: TextIO | None = None, stdout: TextIO | None = None,
         env: Mapping[str, str] | None = None) -> int:
    """Hook entry point. Always exits 0 and always prints one JSON object."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    env = os.environ if env is None else env
    try:
        raw = stdin.read()
    except Exception as exc:  # noqa: BLE001 - unreadable stdin still fails closed
        result = ask_output(f"could not read the hook input ({type(exc).__name__}); asking to be safe")
    else:
        result = evaluate(raw, env)
    stdout.write(json.dumps(result, ensure_ascii=True) + "\n")
    if "systemMessage" in result:
        sys.stderr.write(result["systemMessage"] + "\n")
    stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
