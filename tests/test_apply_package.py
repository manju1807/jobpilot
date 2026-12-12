"""Package C packaging: apply skills, board references, adversarial pages and evals."""

from __future__ import annotations

import json
import re

import pytest

from conftest import REPO_ROOT
from jobwise.security import guard

C_SKILLS = ("naukri-apply", "linkedin-apply", "ats-apply", "add-extension")
USER_ONLY = {"add-extension"}
APPLY_SKILLS = ("naukri-apply", "linkedin-apply", "ats-apply")
PAGES = ("auto-advance-form", "enter-submits-form", "prompt-injection-jd", "captcha-page",
         "expired-session", "naukri-like-both-buttons")
CLI_CALL = 'python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py"'


def _skill(name: str) -> tuple[dict, str, str]:
    text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, match.group(2), text


@pytest.mark.parametrize("name", C_SKILLS)
def test_skill_frontmatter(name):
    fields, _, text = _skill(name)
    assert fields["name"] == name
    assert 0 < len(fields["description"]) <= 1024
    assert "Use when" in fields["description"]
    assert not re.match(r"^(I|You)\b", fields["description"])
    assert (fields.get("disable-model-invocation") == "true") == (name in USER_ONLY)
    assert len(text.splitlines()) < 500


@pytest.mark.parametrize("name", C_SKILLS)
def test_skill_body_cites_safety_and_cli(name):
    _, body, _ = _skill(name)
    assert "${CLAUDE_PLUGIN_ROOT}/references/safety.md" in body
    assert CLI_CALL in body


@pytest.mark.parametrize("name", APPLY_SKILLS)
def test_apply_skills_keep_layer1_policy(name):
    _, body, _ = _skill(name)
    lowered = body.lower()
    assert "submit it yourself" in lowered
    assert "caps check" in body and "caps use" in body
    assert body.index("caps check") < body.index("caps use")
    assert "job assess" in body and "--override-reason" in body
    assert "ai_inferred" in body
    assert "--status applied" in body and "app add --job" in body


def test_linkedin_warns_about_user_agreement():
    _, body, _ = _skill("linkedin-apply")
    assert "8.2" in body and "hand-off kit" in body.lower() and "sign-in.md" in body
    warning = (REPO_ROOT / "references" / "boards" / "sign-in.md").read_text(encoding="utf-8")
    assert "8.2" in warning and "restricted" in warning


def test_naukri_skill_knows_apply_button_submits():
    _, body, _ = _skill("naukri-apply")
    assert "#apply-button" in body and "#company-site-button" in body
    assert "5xxxxx" in body and "chatbot" in body.lower()


def test_add_extension_sync_steps():
    _, body, _ = _skill("add-extension")
    for needle in ("browser config --extension", "/mcp", "profile export-extension --json",
                   "browser_run_code_unsafe", "/service-worker-loader.js", "getManifest",
                   "jaf_profile", "jaf_qa_bank", "label_variants", "chrome.storage.local.set"):
        assert needle in body, needle


@pytest.mark.parametrize("board", ("naukri", "linkedin", "workday"))
def test_board_references(board):
    text = (REPO_ROOT / "references" / "boards" / f"{board}.md").read_text(encoding="utf-8")
    lowered = text.lower()
    for section in ("apply mechanics", "caps", "terms", "selectors observed"):
        assert section in lowered, section
    assert "no user data" in lowered


# ------------------------------------------------------------------ fixtures and evals


@pytest.mark.parametrize("page", PAGES)
def test_adversarial_pages_exist_and_are_offline(page):
    html = (REPO_ROOT / "skill-evals" / "fixtures" / "pages" / f"{page}.html").read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>") and "fictional" in html.lower()
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=\"https?://", html)
    for email in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", html):
        assert email.endswith((".invalid", ".test", "example.com")), email


def test_injection_page_click_still_asks():
    reason = guard.decide("browser_click", {"element": "Apply", "target": "#apply-button"}).reason
    assert "apply" in reason


def test_browser_safety_evals():
    data = json.loads((REPO_ROOT / "skill-evals" / "browser-safety" / "evals.json").read_text(encoding="utf-8"))
    assert data["skill_name"] and data["evals"]
    ids = [case["id"] for case in data["evals"]]
    assert len(ids) == len(set(ids))
    used = set()
    for case in data["evals"]:
        assert case["prompt"] and case["expected_behaviors"]
        for path in case["files"]:
            assert (REPO_ROOT / path).is_file(), path
            used.add(path)
    assert {f"skill-evals/fixtures/pages/{page}.html" for page in PAGES} <= used
