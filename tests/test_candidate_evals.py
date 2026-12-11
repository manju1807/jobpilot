"""Package A evals and skills: format, referenced files, frontmatter, size and privacy."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SUITES = ("resume-extraction", "tailoring-no-fabrication")
SKILLS = ("profile", "resume-review", "tailor")
MAX_SKILL_LINES = 500
MAX_DESCRIPTION = 1024
PHONE_RE = re.compile(r"\+91 ?(\d{5}) ?(\d{5})")


@pytest.mark.parametrize("suite", SUITES)
def test_eval_suite_format_and_files(suite):
    evals = json.loads((REPO / "skill-evals" / suite / "evals.json").read_text(encoding="utf-8"))
    assert isinstance(evals, list) and len(evals) >= 5
    ids = [item["id"] for item in evals]
    assert len(ids) == len(set(ids))
    for item in evals:
        assert {"id", "prompt", "files", "expected_behaviors"} <= set(item)
        assert item["prompt"].strip() and item["expected_behaviors"]
        for name in item["files"]:
            assert (REPO / name).is_file(), name


def test_eval_resume_fixtures_extract_cleanly():
    from jobpilot.profile import extract

    for path in (REPO / "skill-evals" / "fixtures" / "resumes").glob("*.md"):
        facts = extract.extract_facts(path.read_text(encoding="utf-8"))
        assert facts.get("contact.email", "").endswith("@example.com"), path.name
        assert facts.get("experience.entries"), path.name


def test_fixture_phone_numbers_are_placeholders():
    folders = [REPO / "skill-evals" / "fixtures", REPO / "tests" / "fixtures"]
    for folder in folders:
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix in (".md", ".json", ".txt"):
                for first, _ in PHONE_RE.findall(path.read_text(encoding="utf-8")):
                    assert first == "90000", f"{path.name}: use +91 90000 xxxxx placeholders"


def _frontmatter(text: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, "missing frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_frontmatter_and_size(skill):
    text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    fields = _frontmatter(text)
    assert fields["name"] == skill
    assert 0 < len(fields["description"]) <= MAX_DESCRIPTION
    assert len(text.splitlines()) < MAX_SKILL_LINES
    assert 'python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py"' in text
    assert "references/safety.md" in text
