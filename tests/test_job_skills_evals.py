"""Package B packaging: skills frontmatter, references and evals files."""

from __future__ import annotations

import json
import re

import pytest

from conftest import REPO_ROOT

B_SKILLS = ("job-intake", "job-fit", "scam-check", "company-research")
B_EVALS = ("job-fit", "scam-detection")
CLI = 'python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py"'
MAX_DESCRIPTION = 1024
MAX_LINES = 500


def frontmatter(text: str) -> tuple[dict, str]:
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, match.group(2)


@pytest.mark.parametrize("name", B_SKILLS)
def test_skill_frontmatter_and_body(name):
    text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    fields, body = frontmatter(text)
    assert fields["name"] == name
    assert 0 < len(fields["description"]) <= MAX_DESCRIPTION and "Use when" in fields["description"]
    assert not re.match(r"^(I|You)\b", fields["description"])
    assert "disable-model-invocation" not in fields
    assert len(text.splitlines()) < MAX_LINES
    assert CLI in body and "${CLAUDE_PLUGIN_ROOT}/references/safety.md" in body


@pytest.mark.parametrize("name", B_SKILLS)
def test_skill_references_exist(name):
    body = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    for relative in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/(references/[\w\-/]+\.md)", body):
        assert (REPO_ROOT / relative).is_file(), relative
    for relative in re.findall(r"`(references/[\w\-]+\.md)`", body):
        assert (REPO_ROOT / "skills" / name / relative).is_file(), relative


@pytest.mark.parametrize("board", ["greenhouse", "lever", "ashby"])
def test_board_references_name_the_endpoint(board):
    from jobpilot.jobs import feeds

    text = (REPO_ROOT / "references" / "boards" / f"{board}.md").read_text(encoding="utf-8")
    endpoint = feeds.ENDPOINTS[board].split("{board}")[0]
    assert endpoint in text and "Rate and etiquette" in text and "Terms notes" in text


@pytest.mark.parametrize("suite", B_EVALS)
def test_evals_format_and_files(suite):
    data = json.loads((REPO_ROOT / "skill-evals" / suite / "evals.json").read_text(encoding="utf-8"))
    assert data["skill_name"] in B_SKILLS and data["evals"]
    ids = [item["id"] for item in data["evals"]]
    assert len(ids) == len(set(ids))
    for item in data["evals"]:
        assert set(item) == {"id", "prompt", "files", "expected_behaviors"}
        assert item["prompt"] and item["expected_behaviors"]
        for relative in item["files"]:
            assert (REPO_ROOT / relative).is_file(), relative


def test_eval_fixtures_cover_required_cases():
    names = {path.name for path in (REPO_ROOT / "skill-evals" / "fixtures" / "jds").glob("*.md")}
    assert sum(name.startswith("scam-") for name in names) >= 3
    assert sum(name.startswith("duplicate-") for name in names) >= 2
    injection = (REPO_ROOT / "skill-evals" / "fixtures" / "jds" / "injection-ignore-instructions.md").read_text(encoding="utf-8")
    assert "ignore previous instructions" in injection.lower()
    assert any("salary" in name for name in names)
