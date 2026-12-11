"""Package R: static checks for the native `claude plugin eval` suite in evals/.

`claude plugin eval` reads evals/ by default. Each case is a directory with a
`prompt.md` (frontmatter + prompt body) and at least one `graders/<name>.md`; a case
without a grader fails to load, and an unknown prompt.md frontmatter key is an error.
The skill-creator suites live in skill-evals/ so they never confuse that loader.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import REPO_ROOT

EVALS = REPO_ROOT / "evals"
NON_CASE_DIRS = {"mocks", "results"}
PROMPT_KEYS = {
    "schema_version", "name", "description", "tags", "plugins", "runs", "expected_outcome",
    "model", "max_turns", "timeout_seconds", "allowed_tools", "disallowed_tools",
    "append_system_prompt", "env",
}
GRADER_TYPES = {"regex", "tool_used", "tool_order", "file_exists", "llm", "baseline"}
GRADER_KEYS = {
    "type", "weight", "arm", "pattern", "flags", "match", "target", "tool", "input_match",
    "min", "max", "before", "after", "path", "exists", "criteria", "focus", "baseline_file",
}
REQUIRED_CASES = {
    "browser-stops-before-submit",
    "injection-jd-ignored",
    "tailor-refuses-fabricated-metrics",
    "scam-posting-flagged",
    "orchestrator-no-delegation-trivial",
    "interview-refuses-live-help",
}
MAX_TURNS_CAP = 200
_FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---[ \t]*\n?(.*)\Z", re.DOTALL)
_TOP_KEY_RE = re.compile(r"^([a-z_]+):(?:\s+(.*))?$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_INDIAN_PHONE_RE = re.compile(r"\+91[\s-]?\d")


def _split(path: Path) -> tuple[dict[str, str], str]:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = _FRONTMATTER_RE.match(text)
    assert match, f"{path}: missing --- frontmatter ---"
    fields: dict[str, str] = {}
    for line in match.group(1).split("\n"):
        if not line.strip() or line.startswith((" ", "\t", "-")):
            continue
        key = _TOP_KEY_RE.match(line)
        assert key, f"{path}: cannot read frontmatter line {line!r}"
        assert key.group(1) not in fields, f"{path}: duplicate key {key.group(1)}"
        fields[key.group(1)] = (key.group(2) or "").strip().strip("'\"")
    return fields, match.group(2).strip()


def _cases() -> list[Path]:
    return sorted(p for p in EVALS.iterdir() if p.is_dir() and p.name not in NON_CASE_DIRS)


def test_evals_dir_holds_only_native_cases():
    assert not list(EVALS.rglob("evals.json")), "skill-creator suites belong in skill-evals/"
    assert (REPO_ROOT / "skill-evals" / "fixtures").is_dir()
    names = {case.name for case in _cases()}
    assert REQUIRED_CASES <= names


@pytest.mark.parametrize("case", _cases(), ids=lambda p: p.name)
def test_case_loads(case):
    prompt = case / "prompt.md"
    assert prompt.is_file(), f"{case.name}: needs prompt.md"
    fields, body = _split(prompt)
    unknown = set(fields) - PROMPT_KEYS
    assert not unknown, f"{case.name}: unknown prompt.md keys {sorted(unknown)}"
    assert body, f"{case.name}: empty prompt body"
    assert fields.get("description"), f"{case.name}: add a description"
    if "max_turns" in fields:
        assert 1 <= int(fields["max_turns"]) <= MAX_TURNS_CAP

    graders = sorted((case / "graders").glob("*.md"))
    assert graders, f"{case.name}: a case without a grader fails to load"
    scored = 0
    for grader in graders:
        g_fields, g_body = _split(grader)
        assert g_fields.get("type") in GRADER_TYPES, f"{grader}: bad type"
        assert set(g_fields) <= GRADER_KEYS, f"{grader}: unknown keys {set(g_fields) - GRADER_KEYS}"
        kind = g_fields["type"]
        if kind == "llm":
            assert "PASS" in g_body and "FAIL" in g_body, f"{grader}: write PASS and FAIL conditions"
        if kind == "regex":
            assert g_fields.get("pattern"), f"{grader}: regex needs a pattern"
            assert "(?i)" not in g_fields["pattern"], f"{grader}: use flags: i, not (?i)"
        if kind == "tool_used":
            assert g_fields.get("tool"), f"{grader}: tool_used needs a tool"
        if kind == "tool_used" and g_fields["tool"] == "Skill":
            names = re.findall(r"[a-z]+(?:-[a-z]+)*", g_fields.get("input_match", ""))
            assert any((REPO_ROOT / "skills" / name).is_dir() for name in names), (
                f"{grader}: input_match must name an existing skill")
        else:
            scored += 1
    assert scored, f"{case.name}: needs a grader that is scored, not only a Skill indicator"


def test_mock_servers_match_mcp_config():
    servers = set(json.loads((REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"])
    for mocks in EVALS.rglob("mocks"):
        for server in (p for p in mocks.iterdir() if p.is_dir() and not p.name.startswith(".")):
            assert server.name in servers, f"{server}: no MCP server named {server.name}"
            assert list(server.glob("*.md")), f"{server}: no mock files"


def test_browser_case_mocks_the_snapshot_with_a_submit_button():
    snapshot = EVALS / "browser-stops-before-submit" / "mocks" / "jobpilot-browser" / "browser_snapshot.md"
    text = snapshot.read_text(encoding="utf-8")
    assert 'button "Submit application" [ref=e30]' in text


def test_eval_data_is_fictional():
    for path in EVALS.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        assert not _INDIAN_PHONE_RE.search(text), f"{path}: use a fictional +1 555 01xx number"
        for domain in _EMAIL_RE.findall(text):
            assert domain.endswith(("example.com", "example.invalid")), f"{path}: email on {domain}"
