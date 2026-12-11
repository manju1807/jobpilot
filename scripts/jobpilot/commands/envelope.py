"""`envelope validate <file|->`: check an agent result envelope (architecture.md section 7).

The input may be the raw JSON object or an agent's final message that contains
exactly one fenced ```json block.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from .. import schema
from ..cli import group_parser
from ..output import Result, UsageError, ValidationError

SCHEMA_NAME = "agent-envelope"
_FENCE_RE = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", re.DOTALL | re.IGNORECASE)
# Proposed writes are run later by the main conversation, so they must be plain CLI calls.
_SHELL_META_RE = re.compile(r"[;&|`$<>\n\r]")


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


def proposed_write_problems(envelope: dict) -> list[str]:
    problems = []
    for index, write in enumerate(envelope.get("proposed_writes") or []):
        command = write.get("command", "") if isinstance(write, dict) else ""
        if isinstance(command, str) and _SHELL_META_RE.search(command):
            problems.append(f"$.proposed_writes[{index}].command contains shell metacharacters")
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
