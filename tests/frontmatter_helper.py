"""Reusable, stdlib-only parser for the YAML frontmatter of SKILL.md and agents/*.md.

Claude Code silently ignores frontmatter that does not parse as YAML, so this parser is
deliberately strict about the small YAML subset JobPilot uses:

* ``key: value`` scalars (plain, 'single' or "double" quoted), with true/false booleans;
* block lists (``key:`` followed by ``  - item`` lines);
* comma-separated lists are left as strings; use ``as_list()`` to split them.

It rejects tabs, duplicate keys, unterminated quotes and plain scalars that real YAML
would misread (``: `` or `` #`` inside, or a leading indicator such as ``[`` or ``>``).

Usage::

    from frontmatter_helper import parse_file, as_list
    doc = parse_file(path)          # Frontmatter(fields={...}, body="...", body_lines=N)
    tools = as_list(doc.fields["tools"])
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_BLOCK_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)
_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(?:[ ](.*))?$")
_ITEM_RE = re.compile(r"^[ ]{2,}- (.+)$")
_PLAIN_FORBIDDEN_START = tuple("[]{}>|*&!%@`#,?:-")
_BOOLEANS = {"true": True, "false": False}


class FrontmatterError(ValueError):
    """Raised when a file has no frontmatter or uses YAML this parser does not accept."""


@dataclass(frozen=True)
class Frontmatter:
    fields: dict[str, Any]
    body: str

    @property
    def body_lines(self) -> int:
        return len(self.body.splitlines())


def parse_scalar(raw: str, where: str) -> Any:
    """Parse one scalar value: quoted string, boolean or plain string."""
    value = raw.strip()
    if not value:
        return ""
    quote = value[0]
    if quote in "'\"":
        if len(value) < 2 or value[-1] != quote:
            raise FrontmatterError(f"{where}: unterminated quoted string")
        inner = value[1:-1]
        return inner.replace("''", "'") if quote == "'" else inner.replace('\\"', '"')
    if value.lower() in _BOOLEANS:
        return _BOOLEANS[value.lower()]
    if value.startswith(_PLAIN_FORBIDDEN_START):
        raise FrontmatterError(f"{where}: plain value starts with a YAML indicator; quote it")
    if ": " in value or " #" in value or value.endswith(":"):
        raise FrontmatterError(f"{where}: plain value contains ': ' or ' #'; quote it")
    return value


def _parse_lines(lines: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    current_list: str | None = None
    for number, line in enumerate(lines, start=1):
        where = f"frontmatter line {number}"
        if "\t" in line:
            raise FrontmatterError(f"{where}: tabs are not allowed")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = _ITEM_RE.match(line)
        if item and current_list is not None:
            fields[current_list].append(parse_scalar(item.group(1), where))
            continue
        match = _KEY_RE.match(line)
        if not match:
            raise FrontmatterError(f"{where}: expected 'key: value', got {line!r}")
        key, raw = match.group(1), match.group(2)
        if key in fields:
            raise FrontmatterError(f"{where}: duplicate key {key!r}")
        if raw is None or not raw.strip():
            fields[key], current_list = [], key
        else:
            fields[key], current_list = parse_scalar(raw, where), None
    return fields


def parse_text(text: str) -> Frontmatter:
    """Split a markdown document into parsed frontmatter fields and its body."""
    match = _BLOCK_RE.match(text.lstrip("﻿"))
    if not match:
        raise FrontmatterError("file must start with '---' frontmatter closed by '---'")
    return Frontmatter(fields=_parse_lines(match.group(1).splitlines()), body=match.group(2))


def parse_file(path: Path | str) -> Frontmatter:
    return parse_text(Path(path).read_text(encoding="utf-8"))


def as_list(value: Any) -> list[str]:
    """Normalise a comma-separated string or a YAML list into a list of strings."""
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return []
