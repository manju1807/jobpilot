"""Scam signals for job postings (architecture.md section 12).

Signals, weights and critical flags are documented in
references/rubrics/scam-signals.md. Score = sum of triggered weights, capped at 100.

    high   score >= 60, or any critical signal
    medium 30 <= score < 60
    low    score < 30

The rules are deliberately simple and explainable; the scam-check skill adds the
model's judgement on top and explains every signal to the user.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .. import domains

HIGH_AT, MEDIUM_AT = 60, 30
MAX_SCORE = 100
QUOTE_CHARS = 120
MIN_SLUG_CHARS = 3  # shorter names (HP, GE) are too short to compare with a domain

# Hosts a genuine posting links to without them being the company's own domain:
# job boards, ATS platforms and social profiles (twitter.com/acme is fine).
ATS_DOMAINS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "workday.com", "myworkdayjobs.com", "smartrecruiters.com",
    "naukri.com", "linkedin.com", "indeed.com", "icims.com", "taleo.net", "successfactors.com",
    "bamboohr.com", "workable.com", "instahyre.com", "iimjobs.com", "hirist.com", "foundit.in",
)
SOCIAL_DOMAINS = (
    "twitter.com", "x.com", "facebook.com", "fb.com", "instagram.com", "youtube.com", "youtu.be",
    "github.com", "linkedin.com", "lnkd.in",
)
ALLOWED_LINK_DOMAINS = ATS_DOMAINS + SOCIAL_DOMAINS
# Annual pay that is far above the usual band for a role asking 0-2 years of experience.
ENTRY_LEVEL_CEILING = {"INR": 2_500_000, "USD": 200_000, "EUR": 150_000, "GBP": 130_000, "CAD": 200_000,
                       "AUD": 200_000, "SGD": 220_000, "AED": 600_000}
ENTRY_LEVEL_MAX_YEARS = 2

_EMAIL_RE = re.compile(r"[\w.+\-]+@([\w\-]+(?:\.[\w\-]+)+)", re.I)
_URL_RE = re.compile(r"\bhttps?://([\w\-]+(?:\.[\w\-]+)+)", re.I)
_WEBSITE_RE = re.compile(r"\b(?:www\.)?[\w\-]+\.(?:com|in|io|co|org|net|ai|tech|dev|co\.in)\b", re.I)


@dataclass(frozen=True)
class Signal:
    id: str
    label: str
    weight: int
    critical: bool
    pattern: re.Pattern | None


def _rx(text: str) -> re.Pattern:
    return re.compile(text, re.I)


# A money amount: Rs 1,499 / INR 500 / ₹5000 / $50 / 2000 rupees / 1500/-. The currency
# symbols are not word characters, so they are matched without a \b in front.
_AMOUNT = (r"(?:(?:\brs\.?|\binr|\busd|₹|\$)\s?\d[\d,]*(?:\.\d+)?"
           r"|\b\d[\d,]*(?:\.\d+)?\s?(?:/-|rupees\b|rs\b|inr\b|usd\b|dollars\b))")
_FEE_NAMES = (r"(?:registration|training|joining|processing|verification|security|refundable|onboarding|"
              r"kit|laptop|interview|application|certification|document|deposit)")
# The candidate is told to pay: "you pay/must pay", "please pay", or a sentence that
# starts with pay/deposit/transfer. "We pay the visa fee" is the employer paying.
_PAY_TO_CANDIDATE = (r"(?:\byou\b[^.\n]{0,30}?\b(?:pay|deposit|transfer|remit)|"
                     r"(?:^|[.!?:;\n]\s*|\b(?:please|kindly|then|and|just)\s+|,\s*)(?:pay|deposit|transfer|remit))\b")
_FEE_RX = re.compile(
    _PAY_TO_CANDIDATE + r"[^.]{0,60}?" + _AMOUNT
    + r"|\b" + _FEE_NAMES + r"\s+(?:fee|fees|charges?|deposit|amount)\b[^.]{0,40}?" + _AMOUNT
    + r"|" + _AMOUNT + r"[^.\n]{0,30}?\b" + _FEE_NAMES + r"\s+(?:fee|fees|charges?|deposit)\b",
    re.I | re.M)

TEXT_SIGNALS = (
    Signal("fee_request", "asks the candidate to pay a registration, training or deposit fee", 40, True, _FEE_RX),
    Signal("messaging_only", "contact only through WhatsApp or Telegram", 20, False, _rx(
        r"\b(whatsapp|whats app|telegram)\b[^.\n]{0,60}\b(only|hr|recruiter|contact|message|ping|interview|apply|send)|"
        r"\b(contact|message|ping|apply|send|reach|reply|chat|text)\b[^.\n]{0,40}\b(on|via|through)\s+(whatsapp|telegram)")),
    Signal("offer_without_interview", "offer or selection without an interview", 25, False, _rx(
        r"no interview|without (an? )?interview|direct (joining|selection|offer)|instant (offer|selection|joining)|"
        r"offer letter (will be )?(sent|issued|given) (after|on|upon) (payment|registration|deposit)|"
        r"(selected|shortlisted|hired) without|offer letter (is )?ready|release (the |your )?offer letter|"
        r"guaranteed (job|placement|offer)")),
    Signal("urgency", "pressure to act immediately", 10, False, _rx(
        r"limited (seats|slots|vacancies|positions)|within 24 hours|today only|act now|hurry|last chance|"
        r"offer expires (today|tonight|in \d+ hours)|pay (today|now|immediately)|first come,? first serve")),
    Signal("payment_crypto_giftcard", "payment in crypto or gift cards", 40, True, _rx(
        r"\b(pay|payment|deposit|send|transfer|fee|purchase|buy)\b[^.\n]{0,50}\b(bitcoin|btc|usdt|crypto(currency)?|"
        r"gift ?cards?|itunes card|google play card|amazon (pay )?card)|"
        r"\b(bitcoin|btc|usdt|gift ?cards?)\b[^.\n]{0,40}\b(payment|deposit|fee|reimburse)")),
    Signal("id_documents_early", "asks for ID, bank or card details before an offer", 25, False, _rx(
        r"(send|share|submit|upload|provide|whatsapp)\b[^.\n]{0,60}\b(aadhaa?r|pan card|passport|ssn|"
        r"social security|bank (account|details|statement)|debit card|credit card|cvv|otp)|"
        r"\b(aadhaa?r|pan card|bank details|otp)\b[^.\n]{0,40}\b(before|for) (the )?(interview|selection|offer|registration)")),
    Signal("salary_text_too_good", "unrealistic pay promise", 15, False, _rx(
        r"earn (up to )?(rs\.?|inr|₹|\$)\s?[\d,]+\s*(per|a|/)\s*(day|week)|unlimited (earning|income)|"
        r"earn [\d,]+\s*(daily|weekly)|easy money|no skills? (required|needed)[^.\n]{0,40}(earn|income)")),
)
PERSONAL_EMAIL = Signal("personal_email", "personal email domain for a company role", 20, False, None)
SALARY_ABOVE_BAND = Signal("salary_above_band", "pay far above the usual band for the experience asked", 15, False, None)
NO_COMPANY_SITE = Signal("no_verifiable_company", "no company name or website to verify", 15, False, None)
DOMAIN_MISMATCH = Signal("domain_mismatch", "contact or link domain does not match the company", 15, False, None)
ALL_SIGNALS = (*TEXT_SIGNALS, PERSONAL_EMAIL, SALARY_ABOVE_BAND, NO_COMPANY_SITE, DOMAIN_MISMATCH)


def _quote(text: str, match: re.Match) -> str:
    start = max(0, match.start() - 30)
    return re.sub(r"\s+", " ", text[start:match.end() + 30]).strip()[:QUOTE_CHARS]


def _hit(signal: Signal, quote: str) -> dict:
    return {"id": signal.id, "label": signal.label, "weight": signal.weight,
            "critical": signal.critical, "evidence": quote}


def text_hits(text: str) -> list[dict]:
    hits = []
    for signal in TEXT_SIGNALS:
        found = signal.pattern.search(text)
        if found:
            hits.append(_hit(signal, _quote(text, found)))
    return hits


def _domains(text: str) -> tuple[list[str], list[str]]:
    emails = [domain.lower() for domain in _EMAIL_RE.findall(text)]
    links = [domain.lower() for domain in _URL_RE.findall(text)]
    return emails, links


def _is_allowed_host(domain: str) -> bool:
    """A job board, ATS or social host (any subdomain of one)."""
    return any(domain == host or domain.endswith("." + host) for host in ALLOWED_LINK_DOMAINS)


def _company_slug(company: str | None) -> str:
    return domains.company_slug(company)


def _domain_fits(domain: str, company: str | None) -> bool:
    """The company's own domain (label = slug, acronym or slug+careers/jobs/hr) or an allowed host."""
    if _is_allowed_host(domain):
        return True
    return domains.label_matches_company(domains.registrable_label(domain), company, career_suffixes=True)


def _personal(domain: str, company: str | None) -> bool:
    """A free-mail domain that is not the company's own (an @zoho.com address at Zoho is fine)."""
    if not domains.is_free_mail(domain):
        return False
    return not (company and domains.label_matches_company(domains.registrable_label(domain), company))


def personal_email_hit(text: str, company: str | None) -> dict | None:
    emails, _ = _domains(text)
    personal = [domain for domain in emails if _personal(domain, company)]
    if personal and company:
        return _hit(PERSONAL_EMAIL, f"contact email on {personal[0]} for {company}")
    if personal:
        return _hit(PERSONAL_EMAIL, f"contact email on {personal[0]}")
    return None


def salary_hit(job: dict) -> dict | None:
    ceiling = ENTRY_LEVEL_CEILING.get((job.get("currency") or "").upper())
    pay = job.get("salary_max") or job.get("salary_min")
    asked = job.get("exp_max") if job.get("exp_max") is not None else job.get("exp_min")
    if not ceiling or not pay or asked is None or asked > ENTRY_LEVEL_MAX_YEARS:
        return None
    if pay < ceiling:
        return None
    return _hit(SALARY_ABOVE_BAND, f"{job.get('salary_text') or pay} for {asked:g} years asked")


def company_site_hit(job: dict, text: str) -> dict | None:
    if not job.get("company"):
        return _hit(NO_COMPANY_SITE, "the posting does not name the company")
    _, links = _domains(text)
    has_site = bool(job.get("url")) or bool(links) or bool(_WEBSITE_RE.search(text))
    return None if has_site else _hit(NO_COMPANY_SITE, f"no website or link for {job['company']}")


def domain_mismatch_hit(job: dict, text: str) -> dict | None:
    company = job.get("company")
    if len(_company_slug(company)) < MIN_SLUG_CHARS:
        return None
    emails, links = _domains(text)
    url_domain = _URL_RE.search(job.get("url") or "")
    candidates = [d for d in emails if not domains.is_free_mail(d)] + links
    candidates += [url_domain.group(1).lower()] if url_domain else []
    wrong = [domain for domain in candidates if not _domain_fits(domain, company)]
    return _hit(DOMAIN_MISMATCH, f"{wrong[0]} does not match {company}") if wrong else None


def risk_level(score: int, critical: bool) -> str:
    if critical or score >= HIGH_AT:
        return "high"
    return "medium" if score >= MEDIUM_AT else "low"


def evaluate(job: dict) -> dict:
    """Rule-based scam score for a job row; pure function (no I/O)."""
    text = "\n".join(filter(None, (job.get("title"), job.get("salary_text"), job.get("jd_text"))))
    hits = text_hits(text)
    for check in (personal_email_hit(text, job.get("company")), salary_hit(job),
                  company_site_hit(job, text), domain_mismatch_hit(job, text)):
        if check:
            hits.append(check)
    score = min(MAX_SCORE, sum(hit["weight"] for hit in hits))
    critical = any(hit["critical"] for hit in hits)
    return {
        "score": score,
        "risk": risk_level(score, critical),
        "critical": critical,
        "signals": hits,
        "reasons": [f"{hit['label']}: \"{hit['evidence']}\"" for hit in hits],
    }
