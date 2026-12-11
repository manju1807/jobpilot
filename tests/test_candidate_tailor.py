"""profile/tailor.py: unsupported-claim detection for tailored resumes."""

from __future__ import annotations

from pathlib import Path

from jobpilot.profile import tailor

FIXTURES = Path(__file__).parent / "fixtures"
ORIGINAL = (FIXTURES / "resume_basic.md").read_text(encoding="utf-8")


def _claims(result: dict, kind: str) -> set[str]:
    return {c["claim"] for c in result["unsupported_claims"] if c["type"] == kind}


def test_reordered_and_trimmed_resume_passes():
    tailored = (FIXTURES / "resume_tailored_ok.md").read_text(encoding="utf-8")
    result = tailor.check_claims(ORIGINAL, tailored, [])
    assert result["ok"], result["unsupported_claims"]


def test_fabricated_resume_lists_every_claim_type():
    tailored = (FIXTURES / "resume_tailored_fabricated.md").read_text(encoding="utf-8")
    result = tailor.check_claims(ORIGINAL, tailored, [])
    assert not result["ok"]
    assert {"25,000", "70%", "6"} <= _claims(result, "number")
    assert _claims(result, "date") == {"Jan 2021"}
    assert {"graphql", "next.js", "kubernetes"} <= _claims(result, "skill")
    assert _claims(result, "employer") == {"Orbital Payments"}
    assert "Senior Software Engineer" in _claims(result, "title")
    for claim in result["unsupported_claims"]:
        assert claim["reason"] and claim["line"]


def test_trusted_facts_back_new_claims():
    tailored = ORIGINAL.replace("- Languages: JavaScript", "- Languages: Go, JavaScript")
    facts = [{"key": "skills.go", "value": {"name": "go", "where": "user"}, "provenance": "user_confirmed"}]
    assert tailor.check_claims(ORIGINAL, tailored, facts)["ok"]


def test_ai_inferred_facts_do_not_back_claims():
    tailored = ORIGINAL.replace("- Languages: JavaScript", "- Languages: Go, JavaScript")
    facts = [{"key": "skills.go", "value": {"name": "go"}, "provenance": "ai_inferred"}]
    result = tailor.check_claims(ORIGINAL, tailored, facts)
    assert _claims(result, "skill") == {"go"}
    assert result["facts_used"] == 0


def test_number_units_must_match_for_percentages():
    tailored = ORIGINAL.replace("migrate 14 legacy", "migrate 14 legacy").replace(
        "6 manual spreadsheets", "6% of manual spreadsheets")
    result = tailor.check_claims(ORIGINAL, tailored, [])
    assert _claims(result, "number") == {"6%"}


def test_numbers_from_confirmed_facts_are_allowed():
    tailored = ORIGINAL.replace("1,200 finance users", "1,500 finance users")
    facts = [{"key": "achievements.dashboard_users", "value": 1500, "provenance": "user_confirmed"}]
    assert tailor.check_claims(ORIGINAL, tailored, facts)["ok"]


def test_summarise_text():
    result = tailor.check_claims(ORIGINAL, ORIGINAL.replace("40%", "45%"), [])
    text = tailor.summarise(result)
    assert "1 unsupported claim" in text and "45%" in text
    assert tailor.summarise(tailor.check_claims(ORIGINAL, ORIGINAL, [])).startswith("tailor-check: no")
