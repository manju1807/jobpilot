"""The onboarding skills (help, next, import) stay in sync with the rest of the plugin."""

from __future__ import annotations

import re

import pytest

from conftest import REPO_ROOT
from frontmatter_helper import parse_file

SKILL_FILES = sorted((REPO_ROOT / "skills").glob("*/SKILL.md"))
SKILLS = sorted(path.parent.name for path in SKILL_FILES)
USER_ONLY = sorted(path.parent.name for path in SKILL_FILES
                   if parse_file(path).fields.get("disable-model-invocation") is True)
SAFETY = "${CLAUDE_PLUGIN_ROOT}/references/safety.md"


def body(name: str) -> str:
    return parse_file(REPO_ROOT / "skills" / name / "SKILL.md").body


def catalogue_rows(text: str) -> dict[str, str]:
    """{skill name: row text} for every `/jobwise:<name>` table row in the help catalogue."""
    rows = {}
    for line in text.splitlines():
        match = re.match(r"\| `/jobwise:([a-z0-9-]+)` \|(.*)\|$", line)
        if match:
            rows[match.group(1)] = match.group(2)
    return rows


def test_help_catalogue_lists_every_skill():
    rows = catalogue_rows(body("help"))
    assert sorted(rows) == SKILLS


def test_help_marks_exactly_the_user_only_skills():
    rows = catalogue_rows(body("help"))
    marked = sorted(name for name, text in rows.items() if "*type it*" in text)
    assert marked == USER_ONLY and USER_ONLY  # setup, doctor, add-extension


def test_help_and_next_only_read():
    for name in ("help", "next"):
        text = body(name)
        flat = " ".join(text.split())
        assert "only reads" in flat and "never runs a write" in flat
        for verb in ("import-resume", "app add", "job add", "set-fact", "--confirm"):
            assert verb not in text, f"{name} must not run `{verb}`"


def test_next_rules_point_at_real_skills_in_priority_order():
    text = body("next")
    rules = re.findall(r"^\| (\d+) \|", text, re.MULTILINE)
    assert rules == [str(n) for n in range(1, len(rules) + 1)] and len(rules) >= 10
    assert text.index("/jobwise:import") < text.index("/jobwise:profile confirm") < text.index("/jobwise:weekly-review")
    assert "not set up" in text and "/jobwise:setup" in text


@pytest.mark.parametrize("name", ["next", "import"])
def test_untrusted_data_skills_cite_safety(name):
    assert SAFETY in body(name)


def test_import_previews_and_asks_before_writes():
    text = body("import")
    assert text.index("--dry-run") < text.index("--fetch")
    assert "never** fetched" in text  # LinkedIn and Naukri pages
    assert "Never pass `--confirm`" in text
    for question in ("Import this resume?", "Import this backup?", "Import this tracker?", "Import these jobs?"):
        assert question in text


def test_setup_points_to_the_onboarding_skills():
    text = body("setup")
    for name in ("import", "help", "next"):
        assert f"/jobwise:{name}" in text
