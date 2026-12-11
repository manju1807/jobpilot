"""M2-M4 scam signals and L5 work-email check, on the shared domains helpers."""

from __future__ import annotations

import pytest

from jobpilot import domains
from jobpilot.commands import contact
from jobpilot.scoring import resume as resume_scoring
from jobpilot.scoring import scam


def evaluate(text: str, company: str | None = "Acme", url: str | None = "https://acme.example/jobs/1") -> dict:
    return scam.evaluate({"company": company, "url": url, "title": "Engineer", "jd_text": text})


def ids(result: dict) -> set[str]:
    return {signal["id"] for signal in result["signals"]}


# --------------------------------------------------------------- M2 fee_request


def test_employer_paying_a_fee_is_not_critical():
    result = evaluate("We pay the visa fee and relocation for the selected candidate.")
    assert "fee_request" not in ids(result) and not result["critical"]


def test_pay_rupees_to_confirm_is_high():
    result = evaluate("Pay ₹5000 to confirm your seat.")
    assert "fee_request" in ids(result) and result["risk"] == "high"


@pytest.mark.parametrize("text", [
    "You must pay $50 for the background check.",
    "Kindly deposit Rs. 2,000 as a refundable security amount.",
    "A registration fee of INR 999 applies.",
    "The training fee is 1500/- payable before joining.",
    "Transfer 3000 rupees to the HR account.",
    "Submit 2500 rupees registration fee today.",
])
def test_candidate_directed_payments_with_an_amount_are_flagged(text):
    assert "fee_request" in ids(evaluate(text)), text


@pytest.mark.parametrize("text", [
    "There is no registration fee. We never ask for a deposit.",
    "We reimburse the certification fee after you join.",
    "Salary of ₹12 LPA, paid monthly.",
    "Our clients pay us a fee for this service.",
    "Security deposit for the company laptop is waived.",
])
def test_fee_words_without_a_candidate_payment_are_not_flagged(text):
    assert "fee_request" not in ids(evaluate(text)), text


def test_currency_symbol_after_a_space_is_an_amount():
    assert "fee_request" in ids(evaluate("Please pay $ 99 now."))


# ------------------------------------------------------------ M3 domain_mismatch


def test_lookalike_careers_domain_is_flagged():
    result = evaluate("Write to hr@acme-careers-desk.xyz with your documents.")
    assert "domain_mismatch" in ids(result)


@pytest.mark.parametrize("text", [
    "Follow us on https://twitter.com/acme",
    "See https://x.com/acme and https://www.linkedin.com/company/acme",
    "Code at https://github.com/acme and videos at https://www.youtube.com/@acme",
    "Apply at https://boards.greenhouse.io/acme/jobs/1 or https://jobs.lever.co/acme/2",
    "Apply on https://acme.wd5.myworkdayjobs.com/careers or https://jobs.ashbyhq.com/acme",
    "Listed on https://www.naukri.com/job-listings-acme and https://jobs.smartrecruiters.com/Acme",
    "Mail careers@acmecareers.example or https://jobs.acme.example",
    "Mail jobs@acmejobs.co.in",
])
def test_company_and_allowed_hosts_are_fine(text):
    assert "domain_mismatch" not in ids(evaluate(text)), text


def test_acronym_domain_matches_a_long_company_name():
    text = "Send your resume to hr@tcs.com or visit https://www.tcs.com/careers"
    result = evaluate(text, company="Tata Consultancy Services Limited", url=None)
    assert "domain_mismatch" not in ids(result) and "personal_email" not in ids(result)


def test_substring_domains_no_longer_pass():
    assert "domain_mismatch" in ids(evaluate("Email hr@acmeholdings-verify.top"))
    assert "domain_mismatch" in ids(evaluate("Email hr@xacme.example"))


# ------------------------------------------------------------ M4 personal_email


def test_company_on_its_own_mail_domain_is_not_personal():
    result = evaluate("Write to hr@zoho.com for this role.", company="Zoho", url="https://zoho.com/careers")
    assert "personal_email" not in ids(result)


def test_free_mail_for_another_company_is_personal():
    result = evaluate("Write to hr@zoho.com for this role.", company="Acme")
    assert "personal_email" in ids(result)
    assert "personal_email" in ids(evaluate("Contact jobs.acme@gmail.com"))


# ------------------------------------------------------------------- helpers


@pytest.mark.parametrize("host, label", [
    ("careers.acme.co.in", "acme"), ("jobs.acme-corp.com", "acmecorp"), ("acme.com.au", "acme"),
    ("a.b.example.org", "b"), ("tcs.com", "tcs"),
])
def test_registrable_label(host, label):
    assert domains.registrable_label(host) == label


def test_company_variants():
    assert domains.company_variants("Tata Consultancy Services Ltd") >= {"tataconsultancyservices", "tcs",
                                                                       "tataconsultancy"}
    assert "infosphere" in domains.company_variants("Infosphere Global Technologies")
    assert domains.company_variants("Zoho Corporation") == {"zoho"}


@pytest.mark.parametrize("domain, free", [
    ("gmail.com", True), ("yahoo.co.in", True), ("outlook.in", True), ("zoho.com", True),
    ("acme.com", False), ("tcs.com", False),
])
def test_one_free_mail_list(domain, free):
    assert domains.is_free_mail(domain) is free


# ------------------------------------------------------------------------ L5


@pytest.mark.parametrize("email, company, work", [
    ("me@lumen.com", "Lumen Ledger Labs", True),
    ("me@lumenledgerlabs.com", "Lumen Ledger Labs", True),
    ("me@tcs.com", "Tata Consultancy Services", True),
    ("me@ab.com", "AB Industries", False),            # label under 3 characters
    ("me@acmeholdings.com", "Acme", False),            # substring, not equality
    ("me@gmail.com", "Google", False),                 # free mail
    ("me@example.com", "Example Systems", True),
    ("me@labs.com", "Lumen Ledger Labs", True),        # a word of the name counts
    ("me@led.com", "Lumen Ledger Labs", False),
    (None, "Acme", False), ("me@acme.com", None, False),
])
def test_is_work_email(email, company, work):
    assert resume_scoring._is_work_email(email, company) is work


def test_contact_privacy_uses_the_shared_list():
    assert contact.private_data_problems({"notes": "reach me at a.b@yahoo.co.in", "company": "Acme"})
    assert not contact.private_data_problems({"notes": "hr@zoho.com", "company": "Zoho"})
    assert contact.private_data_problems({"notes": "hr@zoho.com", "company": "Acme"})


def test_reserved_example_domains_use_the_label_in_front():
    from jobpilot import domains

    assert domains.registrable_label("careers.quillfeather.example.com") == "quillfeather"
    assert domains.registrable_label("jobs.acme.test") == "acme"
    assert domains.registrable_label("example.com") == "example"
