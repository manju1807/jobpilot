"""Static checks for package F2 skills, references and evals (architecture.md 5 and 14)."""

from __future__ import annotations

import json
import re

import pytest

from conftest import REPO_ROOT
from jobpilot.scoring import offer as om

SKILLS = ("interview", "upskill-gap", "salary")
MAX_DESCRIPTION = 1024
MAX_BODY_LINES = 500
CLI_CALL = 'python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py"'
REFERENCE_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/(references/[A-Za-z0-9_\-/]+\.(?:md|json))")


def _frontmatter(text: str) -> tuple[dict, str]:
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    assert match, "missing frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, match.group(2)


@pytest.mark.parametrize("name", SKILLS)
def test_skill_frontmatter_and_body(name):
    text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    fields, body = _frontmatter(text)
    assert fields["name"] == name
    assert 0 < len(fields["description"]) <= MAX_DESCRIPTION
    assert len(text.splitlines()) < MAX_BODY_LINES
    assert CLI_CALL in body
    assert "references/safety.md" in body


@pytest.mark.parametrize("name", SKILLS)
def test_skill_references_exist(name):
    body = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    for ref in REFERENCE_RE.findall(body):
        assert (REPO_ROOT / ref).is_file(), ref


def test_interview_skill_refuses_live_help():
    body = (REPO_ROOT / "skills" / "interview" / "SKILL.md").read_text(encoding="utf-8")
    assert "no live-interview assistance" in body.lower()
    for mode in ("prep", "mock", "debrief", "followup"):
        assert f"## Mode: {mode}" in body


def test_salary_skill_labels_estimates_and_avoids_investment_advice():
    body = (REPO_ROOT / "skills" / "salary" / "SKILL.md").read_text(encoding="utf-8")
    assert "estimate, not tax advice" in body
    assert "Never advise on investments" in body


@pytest.mark.parametrize("name", ["frontend", "backend", "data", "devops", "behavioral"])
def test_interview_reference_has_rubric(name):
    text = (REPO_ROOT / "references" / "interview" / f"{name}.md").read_text(encoding="utf-8")
    assert "rubric" in text.lower()


def test_india_reference_matches_tax_constants():
    text = (REPO_ROOT / "references" / "regions" / "india.md").read_text(encoding="utf-8")
    assert "incometax.gov.in" in text and "Tax year 2026-27" in text
    assert f"₹{om.STANDARD_DEDUCTION:,}" in text
    assert f"₹{om.REBATE_87A_MAX:,}" in text
    for state in om.PROFESSIONAL_TAX:
        assert f"`{state}`" in text, state


def test_global_reference_covers_countries():
    text = (REPO_ROOT / "references" / "regions" / "global.md").read_text(encoding="utf-8")
    for country in ("United States", "United Kingdom", "European Union", "Canada", "Australia", "Singapore"):
        assert country in text


def test_interview_evals_shape():
    data = json.loads((REPO_ROOT / "skill-evals" / "interview-quality" / "evals.json").read_text(encoding="utf-8"))
    cases = data["evals"]
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    for case in cases:
        assert case["prompt"] and case["expected_behaviors"]
        for path in case["files"]:
            assert (REPO_ROOT / path).is_file(), path
    assert any("live" in case["id"] for case in cases)
