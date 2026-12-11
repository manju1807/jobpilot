"""Package R: every CLI call written in a skill or agent must exist in the real CLI.

Skills and agents tell Claude to run `python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py"
<group> <verb> ...`. A renamed verb or flag would only fail at run time, in front of a
user, so this test reads every SKILL.md, skill reference file and agent, pulls out the
commands they mention and checks each group, verb and long flag against the argparse
tree that `scripts/jobpilot.py --help` prints.

Commands are found in four places:
* after `jobpilot.py"` on any line;
* inline code spans such as `app list --due --json`;
* lines of fenced code blocks (continuation lines starting with `--` or `[--` are joined);
* `"command": "..."` values (agent `proposed_writes` examples).
Placeholders such as `<verb>` are skipped.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from conftest import REPO_ROOT

from jobpilot import cli

pytestmark = pytest.mark.integration

GLOBAL_FLAGS = {"--json", "--workspace", "--help", "-h", "--version"}
_AFTER_ENTRY_RE = re.compile(r'jobpilot\.py"?\s+([^\n`]*)')
_INLINE_RE = re.compile(r"`([^`\n]+)`")
_COMMAND_VALUE_RE = re.compile(r'"command"\s*:\s*"([^"]+)"')
_FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_FLAG_RE = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]*)")
_SHELL_BREAK_RE = re.compile(r"\s(?:\||&&|;|<<|>)\s?")
_VERB_RE = re.compile(r"^[a-z][a-z-]*$")
_SKILL_REF_RE = re.compile(r"/jobpilot:([a-z][a-z0-9-]*)")


def _subcommands(parser: argparse.ArgumentParser) -> dict:
    for action in parser._actions:  # noqa: SLF001 - argparse has no public accessor
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            return dict(action.choices)
    return {}


GROUPS = _subcommands(cli.build_parser())


def _doc_files() -> list[Path]:
    files = [
        *REPO_ROOT.glob("skills/*/SKILL.md"),
        *REPO_ROOT.glob("skills/*/references/*.md"),
        *REPO_ROOT.glob("agents/*.md"),
    ]
    return sorted(files)


def _fenced_lines(text: str) -> list[str]:
    lines: list[str] = []
    for block in _FENCE_RE.findall(text):
        for raw in block.split("\n"):
            stripped = raw.strip()
            if lines and (stripped.startswith("--") or stripped.startswith("[--")):
                lines[-1] = f"{lines[-1]} {stripped}"
            else:
                lines.append(stripped)
    return lines


def _candidates(text: str) -> list[str]:
    return [
        *_AFTER_ENTRY_RE.findall(text),
        *_INLINE_RE.findall(text),
        *_COMMAND_VALUE_RE.findall(text),
        *_fenced_lines(text),
    ]


def _parse(command: str) -> tuple[str, str | None, tuple[str, ...]] | None:
    command = _SHELL_BREAK_RE.split(command)[0]
    tokens = command.split()
    if not tokens or tokens[0] not in GROUPS:
        return None
    group = tokens[0]
    verb = None
    if _subcommands(GROUPS[group]):
        if len(tokens) < 2 or not _VERB_RE.match(tokens[1]):
            return None  # bare group name or a <verb> placeholder
        verb = tokens[1]
    return group, verb, tuple(dict.fromkeys(_FLAG_RE.findall(command)))


def _references() -> list[tuple[str, str, str | None, tuple[str, ...]]]:
    found: dict[tuple, None] = {}
    for path in _doc_files():
        rel = path.relative_to(REPO_ROOT).as_posix()
        for command in _candidates(path.read_text(encoding="utf-8")):
            parsed = _parse(command)
            if parsed:
                found[(rel, *parsed)] = None
    return list(found)


REFERENCES = _references()


def test_references_were_found():
    # Guards the extractor itself: the skills mention well over a hundred commands.
    assert len(REFERENCES) >= 100
    groups = {group for _, group, _, _ in REFERENCES}
    assert {"app", "job", "profile", "resume", "contact", "offer", "interview"} <= groups


@pytest.mark.parametrize(
    "rel,group,verb,flags",
    REFERENCES,
    ids=[f"{rel}::{group} {verb or ''}".strip() + (f" {' '.join(flags)}" if flags else "")
         for rel, group, verb, flags in REFERENCES],
)
def test_cli_reference_exists(rel, group, verb, flags):
    parser = GROUPS[group]
    verbs = _subcommands(parser)
    if verbs:
        assert verb in verbs, f"{rel}: `{group} {verb}` is not a CLI verb (have: {sorted(verbs)})"
        parser = verbs[verb]
    accepted = {option for action in parser._actions for option in action.option_strings}  # noqa: SLF001
    unknown = [flag for flag in flags if flag not in accepted | GLOBAL_FLAGS]
    assert not unknown, f"{rel}: `{group} {verb or ''}` does not accept {unknown}"


def test_every_referenced_help_runs(cli):
    """`--help` works for every group and verb the skills rely on."""
    pairs = sorted({(group, verb) for _, group, verb, _ in REFERENCES})
    for group, verb in pairs:
        args = [group, verb] if verb else [group]
        result = cli(*args, "--help")
        assert result.code == 0, f"{' '.join(args)} --help: {result.out}{result.err}"
        assert "usage:" in result.out


@pytest.mark.parametrize("path", _doc_files(), ids=lambda p: p.relative_to(REPO_ROOT).as_posix())
def test_skill_mentions_resolve(path):
    names = set(_SKILL_REF_RE.findall(path.read_text(encoding="utf-8")))
    missing = sorted(name for name in names if not (REPO_ROOT / "skills" / name / "SKILL.md").is_file())
    assert not missing, f"{path.name} mentions skills that do not exist: {missing}"
