"""`envelope validate <file|->`: check an agent result envelope (architecture.md section 7).

The input may be the raw JSON object or an agent's final message that contains
exactly one fenced ```json block.

Every ``proposed_writes[].command`` must also be a single, plain JobPilot CLI call that the
main conversation can run with its arguments passed exactly:

* only characters from a safe set (no shell metacharacters such as ``; & | ` $ < >``, no
  ``( ) { } @ % ^ ! * ? ~ #`` or a backslash, no control characters or Unicode line separators);
* ``shlex.split(posix=True)`` must succeed;
* ``<group> <verb>`` must be on the allow-list ``PROPOSABLE_VERBS``;
* never ``--approval user``, ``--workspace`` or ``--help``;
* ``profile set-fact`` only with provenance ``ai_inferred`` or ``resume_extracted``
  (agents can never claim a fact is user-confirmed or source-verified);
* the arguments must parse with the real CLI parser.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

from .. import schema
from ..cli import group_parser
from ..output import CliError, Result, UsageError, ValidationError

SCHEMA_NAME = "agent-envelope"
_FENCE_RE = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", re.DOTALL | re.IGNORECASE)
# Proposed writes are run later by the main conversation, so they must be plain CLI calls.
_UNSAFE_CHARS_RE = re.compile(r"[;&|`$<>(){}@%^!*?~#\\\x00-\x1f\x7f\u0085\u2028\u2029]")
PROPOSABLE_VERBS = {
    "job": frozenset({"add", "feed", "note", "assess", "scam", "dedup"}),
    "app": frozenset({"add", "update"}),
    "contact": frozenset({"add", "log-outreach", "update-outreach"}),
    "interview": frozenset({"add", "note"}),
    "offer": frozenset({"add"}),
    "resume": frozenset({"add"}),
    "profile": frozenset({"set-fact"}),
}
PROPOSABLE_PROVENANCES = frozenset({"ai_inferred", "resume_extracted"})
FORBIDDEN_FLAGS = ("--workspace", "--help", "-h", "--version")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "envelope", "check agent result envelopes")
    validate = verbs.add_parser("validate", help="validate an envelope file, or - for stdin")
    validate.add_argument("source", help="path to a .json/.md file, or - to read stdin")
    validate.set_defaults(func=cmd_validate)


def read_source(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    path = Path(source)
    if not path.is_file():
        raise UsageError(f"file not found: {source}")
    return path.read_text(encoding="utf-8")


def extract_envelope(text: str) -> Any:
    """Parse raw JSON, or the single fenced json block inside a message."""
    stripped = text.strip()
    if not stripped:
        raise ValidationError("envelope is empty")
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    blocks = _FENCE_RE.findall(text)
    if len(blocks) != 1:
        raise ValidationError(f"expected exactly one fenced json block, found {len(blocks)}")
    try:
        return json.loads(blocks[0])
    except json.JSONDecodeError as exc:
        raise ValidationError(f"fenced json block is not valid JSON: {exc}") from exc


def _option_values(tokens: list[str], flag: str) -> list[str]:
    """Every value given for ``flag`` as ``--flag value`` or ``--flag=value``."""
    values = []
    for index, token in enumerate(tokens):
        if token == flag and index + 1 < len(tokens):
            values.append(tokens[index + 1])
        elif token.startswith(flag + "="):
            values.append(token.split("=", 1)[1])
    return values


def _parse_problem(tokens: list[str]) -> str:
    from .. import cli

    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.build_parser().parse_args(tokens)
    except (CliError, SystemExit) as exc:
        return f"does not parse: {getattr(exc, 'message', exc)}"
    return ""


def command_problem(command: Any) -> str:
    """Why a proposed command may not be run, or "" when it is acceptable."""
    if not isinstance(command, str) or not command.strip():
        return "is empty"
    unsafe = _UNSAFE_CHARS_RE.search(command)
    if unsafe:
        return f"contains the character {unsafe.group(0)!r}, which is not allowed (shell or special character)"
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as exc:
        return f"cannot be split into arguments ({exc})"
    if len(tokens) < 2 or tokens[1] not in PROPOSABLE_VERBS.get(tokens[0], ()):
        return f"'{' '.join(tokens[:2])}' is not a write agents may propose"
    if any(token in FORBIDDEN_FLAGS or token.startswith("--workspace=") for token in tokens):
        return "uses a flag agents may not propose (--workspace, --help or --version)"
    if "user" in _option_values(tokens, "--approval"):
        return "claims --approval user; only the user can approve"
    if tokens[:2] == ["profile", "set-fact"]:
        provenances = _option_values(tokens, "--provenance")
        if not provenances or not set(provenances) <= PROPOSABLE_PROVENANCES:
            return "profile set-fact must use --provenance ai_inferred or resume_extracted"
    return _parse_problem(tokens)


def proposed_write_problems(envelope: dict) -> list[str]:
    problems = []
    for index, write in enumerate(envelope.get("proposed_writes") or []):
        command = write.get("command", "") if isinstance(write, dict) else ""
        problem = command_problem(command)
        if problem:
            problems.append(f"$.proposed_writes[{index}].command {problem}")
    return problems


def validate_envelope(envelope: Any) -> list[str]:
    errors = schema.validate_named(envelope, SCHEMA_NAME)
    if isinstance(envelope, dict) and not errors:
        errors += proposed_write_problems(envelope)
    return errors


def cmd_validate(args) -> Result:
    envelope = extract_envelope(read_source(args.source))
    errors = validate_envelope(envelope)
    if errors:
        raise ValidationError(f"envelope is invalid ({len(errors)} problem(s))", data={"valid": False, "errors": errors})
    data = {
        "valid": True,
        "agent": envelope["agent"],
        "status": envelope["status"],
        "proposed_writes": len(envelope["proposed_writes"]),
    }
    return Result(data=data, text=f"Envelope from {data['agent']} is valid ({data['status']}).")
