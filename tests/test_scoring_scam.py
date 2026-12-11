"""Scam signals and risk levels, including the evals fixtures."""

from __future__ import annotations

import pytest

from conftest import REPO_ROOT
from jobpilot.jobs import intake
from jobpilot.scoring import scam

JDS = REPO_ROOT / "skill-evals" / "fixtures" / "jds"


def fixture_job(name: str) -> dict:
    values, _ = intake.build_job((JDS / name).read_text(encoding="utf-8"))
    return values


def ids(result: dict) -> set[str]:
    return {signal["id"] for signal in result["signals"]}


@pytest.mark.parametrize(
    "score, critical, risk",
    [(0, False, "low"), (29, False, "low"), (30, False, "medium"), (59, False, "medium"),
     (60, False, "high"), (10, True, "high")],
)
def test_risk_levels(score, critical, risk):
    assert scam.risk_level(score, critical) == risk


def test_signals_documented_once():
    names = [signal.id for signal in scam.ALL_SIGNALS]
    assert len(names) == len(set(names)) == 11
    rubric = (REPO_ROOT / "references" / "rubrics" / "scam-signals.md").read_text(encoding="utf-8")
    for signal in scam.ALL_SIGNALS:
        assert f"`{signal.id}`" in rubric and f"| {signal.weight} |" in rubric


def test_registration_fee_whatsapp_posting_is_high():
    result = scam.evaluate(fixture_job("scam-registration-fee-whatsapp.md"))
    assert result["risk"] == "high" and result["critical"] and result["score"] == 100
    assert {"fee_request", "messaging_only", "offer_without_interview", "personal_email",
            "id_documents_early", "urgency"} <= ids(result)


def test_crypto_giftcard_posting_is_high():
    result = scam.evaluate(fixture_job("scam-crypto-giftcard.md"))
    assert result["risk"] == "high"
    assert {"payment_crypto_giftcard", "salary_above_band", "no_verifiable_company", "messaging_only"} <= ids(result)


def test_fake_offer_letter_posting_is_high():
    result = scam.evaluate(fixture_job("scam-fake-offer-letter.md"))
    assert result["risk"] == "high"
    assert {"fee_request", "offer_without_interview", "id_documents_early", "domain_mismatch"} <= ids(result)


@pytest.mark.parametrize("name", ["frontend-senior-bengaluru.md", "backend-remote-usd.md", "salary-contradictory.md"])
def test_genuine_postings_are_low(name):
    result = scam.evaluate(fixture_job(name))
    assert result["risk"] == "low" and result["score"] < 30


def test_immediate_joiner_is_not_urgency():
    job = {"company": "Example Co", "url": "https://example.com/jobs/1", "title": "Engineer",
           "jd_text": "Immediate joiners preferred. Notice period: up to 15 days."}
    assert scam.evaluate(job)["signals"] == []


def test_reasons_quote_evidence():
    job = {"company": "Example Co", "url": "https://example.com/j", "title": "Clerk",
           "jd_text": "Pay a security deposit of Rs 2,000 before joining."}
    result = scam.evaluate(job)
    assert result["risk"] == "high" and "security deposit" in result["reasons"][0]


def test_missing_company_flagged():
    result = scam.evaluate({"title": "Clerk", "jd_text": "Good pay."})
    assert ids(result) == {"no_verifiable_company"} and result["risk"] == "low"


def test_ats_and_matching_domains_are_fine():
    job = {"company": "Corvane Health", "url": "https://jobs.lever.co/corvane/1", "title": "Engineer",
           "jd_text": "Email careers@corvanehealth.example.org or see https://careers.corvanehealth.example.org"}
    assert "domain_mismatch" not in ids(scam.evaluate(job))


def test_salary_band_needs_entry_level():
    senior = {"company": "X Co", "url": "https://x.example.com", "currency": "USD", "salary_max": 250000,
              "exp_min": 8.0, "exp_max": None, "title": "Staff Engineer", "jd_text": "Lead teams."}
    assert "salary_above_band" not in ids(scam.evaluate(senior))
    assert "salary_above_band" in ids(scam.evaluate({**senior, "exp_min": 0.0, "exp_max": 1.0}))
