"""Package R: release documents exist and stay in sync with the plugin."""

from __future__ import annotations

import json
import re

import pytest

from conftest import REPO_ROOT

RELEASE_FILES = (
    "README.md", "CONTRIBUTING.md", "SECURITY.md", "NOTICE", "CHANGELOG.md", "LICENSE",
    "docs/installation.md", "docs/integrations.md", "docs/privacy.md", "docs/troubleshooting.md",
    "docs/user-guide.md", "docs/cli-reference.md",
    "integrations/google-workspace/README.md", ".github/workflows/ci.yml",
    ".github/PULL_REQUEST_TEMPLATE.md",
)
SKILLS = sorted(p.parent.name for p in REPO_ROOT.glob("skills/*/SKILL.md"))
_LINK_RE = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


@pytest.mark.parametrize("name", RELEASE_FILES)
def test_release_file_exists(name):
    assert (REPO_ROOT / name).is_file(), name


def test_readme_lists_every_skill():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert len(SKILLS) == 26
    missing = [name for name in SKILLS if f"/jobwise:{name}`" not in readme]
    assert not missing, f"README does not list: {missing}"


def test_readme_install_commands_match_marketplace():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    plugin = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    market = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert re.search(r"/plugin marketplace add [\w.-]+/jobwise-kit\b", readme)
    assert "<owner>" not in readme
    assert f"/plugin install {plugin['name']}@{market['name']}" in readme


def test_changelog_has_manifest_version():
    version = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    assert f"## [{version}]" in (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", [n for n in RELEASE_FILES if n.endswith(".md")])
def test_relative_links_resolve(name):
    path = REPO_ROOT / name
    for target in _LINK_RE.findall(path.read_text(encoding="utf-8")):
        if "://" in target or target.startswith("mailto:"):
            continue
        assert (path.parent / target).exists(), f"{name}: broken link {target}"
