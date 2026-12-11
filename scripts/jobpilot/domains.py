"""Email and web domains: free-mail providers, registrable labels and company matching.

One list of free-mail providers serves the scam check, the resume scorer and the
contact privacy check. `label_matches_company` decides whether a domain label such as
``tcs`` or ``acmecareers`` belongs to a company name.
"""

from __future__ import annotations

import re

from .jobs.dedup import normalise_company

FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "ymail.com",
    "outlook.com", "hotmail.com", "live.com", "msn.com", "icloud.com", "me.com", "mac.com",
    "aol.com", "proton.me", "protonmail.com", "rediffmail.com", "mail.com", "zoho.com",
    "zohomail.com", "fastmail.com", "yandex.com", "yandex.ru", "gmx.com", "gmx.net", "qq.com",
    "163.com", "126.com",
})
FREE_MAIL_PREFIXES = ("yahoo.", "ymail.", "gmx.", "yandex.", "hotmail.", "outlook.", "live.")
# Second-level labels under a country code: example.co.in, example.com.au.
COUNTRY_SECOND_LEVELS = ("co", "com", "org", "net", "ac", "gov", "edu", "ltd", "plc", "firm", "gen", "ind")
# Words dropped from the end of a company name when matching it to a domain.
GENERIC_TAIL_WORDS = ("india", "global", "technologies", "technology", "tech", "solutions", "software",
                      "services", "systems", "labs", "group", "consulting", "digital", "international")
CAREER_SUFFIXES = ("careers", "career", "jobs", "hr")
MIN_LABEL_CHARS = 3
MIN_ACRONYM_WORDS = 2


def domain_of(address: str | None) -> str:
    """The lower-case domain of an email address ('' when there is none)."""
    text = str(address or "")
    return text.rsplit("@", 1)[1].strip().lower().rstrip(".") if "@" in text else ""


def is_free_mail(domain: str | None) -> bool:
    """True for a personal webmail domain such as gmail.com or yahoo.co.in."""
    host = str(domain or "").lower().rstrip(".")
    return host in FREE_MAIL_DOMAINS or host.startswith(FREE_MAIL_PREFIXES)


# RFC 2606 / 6761 reserved names used in examples and fixtures: treat the label in front of
# them as the registrable domain, so acme.example.com behaves like acme.com.
RESERVED_SUFFIXES = (("example", "com"), ("example", "net"), ("example", "org"), ("test",), ("example",))


def _strip_reserved(labels: list[str]) -> list[str]:
    for suffix in RESERVED_SUFFIXES:
        if len(labels) > len(suffix) and tuple(labels[-len(suffix):]) == suffix:
            return labels[:-len(suffix)] + ["com"]
    return labels


def registrable_domain(host: str) -> str:
    """The registrable part of a host: careers.acme.co.in -> acme.co.in."""
    labels = _strip_reserved([label for label in host.lower().rstrip(".").split(".") if label])
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in COUNTRY_SECOND_LEVELS:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def registrable_label(host: str) -> str:
    """The organisation label of a host, letters and digits only: jobs.acme-corp.com -> acmecorp."""
    return re.sub(r"[^a-z0-9]", "", registrable_domain(host).split(".")[0])


def _words(company: str | None) -> list[str]:
    return [re.sub(r"[^a-z0-9]", "", word) for word in normalise_company(company).split()
            if re.sub(r"[^a-z0-9]", "", word)]


def company_slug(company: str | None) -> str:
    """The company name without legal suffixes, spaces or punctuation: 'Acme Pvt Ltd' -> 'acme'."""
    return "".join(_words(company))


def company_variants(company: str | None) -> set[str]:
    """Labels a company's own domain may use: the slug, the slug without generic tail words
    ('Infosphere Global Technologies' -> 'infosphere') and the acronym ('Tata Consultancy
    Services' -> 'tcs')."""
    words = _words(company)
    variants = {"".join(words)} if words else set()
    trimmed = list(words)
    while len(trimmed) > 1 and trimmed[-1] in GENERIC_TAIL_WORDS:
        trimmed.pop()
        variants.add("".join(trimmed))
    if len(words) >= MIN_ACRONYM_WORDS:
        variants.add("".join(word[0] for word in words))
    return {variant for variant in variants if len(variant) >= MIN_LABEL_CHARS}


def label_matches_company(label: str, company: str | None, *, career_suffixes: bool = False,
                          word_parts: bool = False) -> bool:
    """True when ``label`` equals a company variant.

    ``career_suffixes`` also accepts variant + careers/jobs/hr (acmecareers);
    ``word_parts`` also accepts one word of the name ('lumen' for Lumen Ledger Labs).
    """
    clean = re.sub(r"[^a-z0-9]", "", str(label or "").lower())
    if len(clean) < MIN_LABEL_CHARS:
        return False
    variants = company_variants(company)
    if word_parts:
        variants |= {word for word in _words(company) if len(word) >= MIN_LABEL_CHARS}
    if clean in variants:
        return True
    return career_suffixes and any(clean == variant + suffix for variant in variants for suffix in CAREER_SUFFIXES)
