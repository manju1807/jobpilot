"""Plugin packaging owned by package F: manifests, skills, references, synonyms."""

from __future__ import annotations

import jobwise
import json
import re

import pytest

from conftest import REPO_ROOT

USER_CONFIG_KEYS = {"type", "title", "description", "required", "default", "options", "multiple",
                    "sensitive", "min", "max"}
F_SKILLS = ("setup", "doctor")


def _load(relative: str):
    return json.loads((REPO_ROOT / relative).read_text(encoding="utf-8"))


def _frontmatter(text: str) -> tuple[dict, str]:
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, match.group(2)


def test_plugin_manifest():
    manifest = _load(".claude-plugin/plugin.json")
    assert manifest["name"] == "jobwise"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"]) and manifest["version"] == jobwise.__version__
    assert manifest["author"]["name"] == "Jobwise contributors"
    assert manifest["repository"] == manifest["homepage"] == manifest["author"]["url"]
    assert manifest["repository"].startswith("https://github.com/")
    assert manifest["license"] == "MIT"
    assert manifest["description"] and manifest["keywords"]
    option = manifest["userConfig"]["workspace_dir"]
    assert option["type"] == "directory"
    assert option["title"] and option["description"]
    assert set(option) <= USER_CONFIG_KEYS


def test_version_matches_package():
    from jobwise import __version__

    assert _load(".claude-plugin/plugin.json")["version"] == __version__


def test_marketplace_manifest():
    market = _load(".claude-plugin/marketplace.json")
    assert market["name"] == "jobwise-kit" and market["owner"]["name"]
    assert market["plugins"] == [{"name": "jobwise", "source": ".", "description": market["plugins"][0]["description"]}]


def test_mcp_config():
    server = _load(".mcp.json")["mcpServers"]["jobwise-browser"]
    assert server == {"command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/integrations/browser/launch.mjs"]}


def test_no_claude_md_at_root():
    assert not (REPO_ROOT / "CLAUDE.md").exists()


def test_license():
    text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "2026 Jobwise contributors" in text


@pytest.mark.parametrize("name", F_SKILLS)
def test_skill_frontmatter_and_body(name):
    text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    fields, body = _frontmatter(text)
    assert fields["name"] == name
    description = fields["description"]
    assert 0 < len(description) <= 1024
    assert "Use when" in description
    assert not re.match(r"^(I|You)\b", description), "description must be third person"
    assert fields["disable-model-invocation"] == "true"
    assert len(text.splitlines()) < 500
    assert 'python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py"' in body
    assert "${CLAUDE_PLUGIN_ROOT}/references/safety.md" in body


def test_setup_points_to_optional_skills():
    body = (REPO_ROOT / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8")
    assert "/jobwise:profile" in body and "/jobwise:add-extension" in body
    assert "${user_config.workspace_dir}" in body


def test_safety_reference_covers_section_9_rules():
    text = (REPO_ROOT / "references" / "safety.md").read_text(encoding="utf-8").lower()
    for phrase in ("password", "captcha", "stealth", "private data", "explicit", "fabricat",
                   "original", "export", "delete-all", "untrusted_web_content", "review and submit it yourself"):
        assert phrase in text, phrase


def test_skill_synonyms():
    synonyms = _load("references/rubrics/skill-synonyms.json")
    assert len(synonyms) >= 150
    seen = {}
    for canonical, aliases in synonyms.items():
        assert canonical == canonical.lower() and isinstance(aliases, list)
        for alias in [canonical, *aliases]:
            assert alias == alias.lower()
            assert alias not in seen, f"{alias!r} is in both {seen.get(alias)!r} and {canonical!r}"
            seen[alias] = canonical
    assert synonyms["react"] == ["react.js", "reactjs"]
    for sample in ("python", "spring boot", "aws", "kubernetes", "pandas", "selenium", "ci/cd", "postgresql"):
        assert sample in synonyms, sample


def test_subpackages_exist():
    package = REPO_ROOT / "scripts" / "jobwise"
    for sub in ("commands", "scoring", "profile", "jobs", "tracker", "security"):
        assert (package / sub / "__init__.py").is_file(), sub


def test_gitignore_blocks_user_data():
    text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("*.db", ".venv/", "node_modules/", ".playwright-mcp/", "__pycache__/", "/.jobwise/"):
        assert pattern in text, pattern


def test_gitignore_does_not_hide_the_package():
    import subprocess

    result = subprocess.run(
        ["git", "check-ignore", "-q", "scripts/jobwise/cli.py"], cwd=REPO_ROOT, check=False
    )
    assert result.returncode == 1, "scripts/jobwise/ must not be git-ignored"
