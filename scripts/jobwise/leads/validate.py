"""Rules for one company hiring-contact record (references/safety.md rule 4).

A record is accepted only when:

* its email is a **role address** - every part of the local part (split on ``.``, ``_``
  or ``-``, at most three parts, letters only) is a hiring word (careers, jobs, hr,
  talent ...) or a qualifier (a region, city, team or the company's own name), and at
  least one part is a hiring word. ``careers.in``, ``hr-india``, ``careers_blr`` and
  ``acmecareers`` pass; ``john.doe``, ``hr.priya`` and ``info`` do not;
* the email's registrable domain is the company's own domain, and is never a free-mail
  provider;
* ``source_url`` (where the address is published) is on the company's own domain or on a
  public applicant-tracking page for that company (boards.greenhouse.io/acme);
* no field carries personal data: no phone numbers, no other email addresses and no
  person fields such as ``contact_name`` or ``phone``.

Nothing is guessed: a record without a source URL is rejected.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from .. import domains

ROLE_WORDS = frozenset({
    "careers", "career", "jobs", "job", "hr", "hiring", "recruit", "recruitment", "recruiting",
    "recruiter", "recruiters", "talent", "talentacquisition", "ta", "people", "peopleops",
    "resume", "resumes", "cv", "apply", "joinus", "work", "workwithus",
})
QUALIFIERS = frozenset({
    # regions and countries
    "india", "global", "intl", "international", "emea", "apac", "latam", "anz", "europe", "asia",
    "in", "us", "usa", "uk", "eu", "sg", "ae", "au", "ca", "de", "fr", "nl", "ie", "jp", "za", "nz",
    # cities
    "blr", "bangalore", "bengaluru", "hyd", "hyderabad", "chennai", "mumbai", "bom", "pune", "delhi",
    "ncr", "gurgaon", "gurugram", "noida", "kolkata", "kochi", "ahmedabad", "jaipur", "coimbatore",
    "london", "berlin", "dublin", "singapore", "dubai", "nyc", "sf", "remote",
    # teams and programmes
    "team", "tech", "engineering", "eng", "it", "campus", "graduates", "grad", "intern", "interns",
    "internship", "internships", "freshers", "lateral", "acquisition", "ops", "operations", "dept",
})
MAX_LOCAL_PARTS = 3
MIN_SPLIT = 2
MIN_JOINED_QUALIFIER = 3
PERSONAL_KEYS = frozenset({
    "phone", "mobile", "telephone", "tel", "whatsapp", "contact_name", "contact_person", "person",
    "first_name", "last_name", "full_name", "linkedin", "linkedin_url", "personal_email",
})
EXTRA_FREE_MAIL = frozenset({
    "pm.me", "protonmail.ch", "tutanota.com", "tuta.io", "hey.com", "mail.ru", "inbox.com",
    "rocketmail.com", "zoho.in", "zohomail.in", "rediff.com", "sify.com",
})
ATS_SUFFIXES = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "myworkdaysite.com",
    "workable.com", "smartrecruiters.com", "icims.com", "jobvite.com", "bamboohr.com",
    "recruitee.com", "breezy.hr", "teamtailor.com", "keka.com", "darwinbox.in", "zohorecruit.com",
    "zohorecruit.in", "freshteam.com", "personio.de", "personio.com", "pinpointhq.com",
)
# A company's own domain can never be one of these: they belong to many unrelated sites.
NOT_COMPANY_SUFFIXES = ATS_SUFFIXES + (
    "linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "foundit.in", "wellfound.com",
    "vercel.app", "netlify.app", "github.io", "pages.dev", "web.app", "herokuapp.com",
    "blogspot.com", "wordpress.com", "wixsite.com", "notion.site", "google.com", "sites.google.com",
)
FIELD_LIMITS = {"name": 120, "industry": 120, "size": 60, "headquarters": 120,
                "hiring_roles": 200, "notes": 500}
URL_MAX = 500
MIN_PHONE_DIGITS = 10
FIELD_ALIASES = {
    "name": ("company", "company_name", "name"),
    "website": ("website", "company_website"),
    "domain": ("domain", "company_domain"),
    "careers_url": ("careers_url", "careers_page"),
    "industry": ("industry",),
    "size": ("size", "company_size", "employees"),
    "headquarters": ("headquarters", "hq", "location"),
    "hiring_roles": ("hiring_roles", "roles"),
    "notes": ("notes",),
    "email": ("email", "hiring_email"),
    "source_url": ("source_url", "source"),
}

_EMAIL_RE = re.compile(r"^([a-z0-9._-]+)@([a-z0-9-]+(?:\.[a-z0-9-]+)+)$")
_LOCAL_RE = re.compile(r"^[a-z]+(?:[._-][a-z]+)*$")
_ANY_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_RE = re.compile(r"\+?\(?\d[\d\s().-]{8,}\d")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")


class Rejected(ValueError):
    """A record that breaks a rule; the message is the reason shown to the user."""


# ------------------------------------------------------------------ text fields


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(item).strip() for item in value if str(item).strip())
    if isinstance(value, dict):
        raise Rejected("a field holds an object; give plain text")
    return " ".join(_CONTROL_RE.sub(" ", str(value)).split())


def _pick(raw: dict, field: str) -> str:
    for key in FIELD_ALIASES[field]:
        if key in raw and _text(raw[key]):
            return _text(raw[key])
    return ""


def _check_free_text(field: str, value: str) -> str:
    if len(value) > FIELD_LIMITS[field]:
        raise Rejected(f"{field} is longer than {FIELD_LIMITS[field]} characters")
    if _ANY_EMAIL_RE.search(value):
        raise Rejected(f"{field} contains an email address; only the role address goes in email")
    for match in _PHONE_RE.finditer(value):
        if sum(char.isdigit() for char in match.group(0)) >= MIN_PHONE_DIGITS:
            raise Rejected(f"{field} contains a phone number; phone numbers are never stored")
    return value


# ------------------------------------------------------------------- domains


def is_free_mail(domain: str) -> bool:
    host = domain.lower().rstrip(".")
    return domains.is_free_mail(host) or host in EXTRA_FREE_MAIL or \
        domains.registrable_domain(host) in EXTRA_FREE_MAIL


def _host_of(value: str) -> str:
    text = value.strip().lower()
    if "://" not in text:
        text = "https://" + text
    try:
        host = urlsplit(text).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _on_suffix(host: str, suffixes: tuple[str, ...]) -> str | None:
    return next((s for s in suffixes if host == s or host.endswith("." + s)), None)


def company_domain(website: str, domain: str) -> str:
    """The registrable domain of the company's website (or of its ``domain`` field)."""
    found = {domains.registrable_domain(h) for h in (_host_of(website), _host_of(domain)) if "." in h}
    if not found:
        raise Rejected("give the company's website or domain (for example https://acme.com)")
    if len(found) > 1:
        raise Rejected(f"website and domain disagree: {', '.join(sorted(found))}")
    registrable = found.pop()
    if is_free_mail(registrable):
        raise Rejected(f"{registrable} is a free-mail provider, not a company domain")
    if _on_suffix(registrable, NOT_COMPANY_SUFFIXES) or _on_suffix(_host_of(website or domain), NOT_COMPANY_SUFFIXES):
        raise Rejected(f"{registrable} is a job board, ATS or shared host, not the company's own website")
    return registrable


# --------------------------------------------------------------------- email


def _company_labels(name: str, registrable: str) -> set[str]:
    labels = domains.company_variants(name) | {domains.registrable_label(registrable),
                                                re.sub(r"[^a-z0-9]", "", name.lower())}
    return {label for label in labels if len(label) >= MIN_JOINED_QUALIFIER}


def _is_part(token: str, labels: set[str]) -> bool:
    """Part of a joined word (acme|careers, hr|team): two-letter codes such as ``in``
    only count with a separator, so a name like ``jobin`` is not read as job + in."""
    if token in ROLE_WORDS or token in labels:
        return True
    return token in QUALIFIERS and len(token) >= MIN_JOINED_QUALIFIER


def _token_has_role(token: str, labels: set[str]) -> bool | None:
    """True: a hiring word; False: an allowed qualifier; None: not allowed."""
    if token in ROLE_WORDS:
        return True
    if token in QUALIFIERS or token in labels:
        return False
    for cut in range(MIN_SPLIT, len(token) - MIN_SPLIT + 1):  # acmecareers, hrteam, careersindia
        head, tail = token[:cut], token[cut:]
        if (head in ROLE_WORDS and _is_part(tail, labels)) or (tail in ROLE_WORDS and _is_part(head, labels)):
            return True
    return None


def role_local_part(local: str, labels: set[str]) -> bool:
    """True when ``local`` is a hiring role address such as careers, hr-india or acmejobs."""
    if not _LOCAL_RE.match(local):
        return False
    tokens = re.split(r"[._-]", local)
    if len(tokens) > MAX_LOCAL_PARTS:
        return False
    kinds = [_token_has_role(token, labels) for token in tokens]
    return None not in kinds and any(kinds)


def check_email(raw: str, name: str, registrable: str) -> str:
    email = raw.strip().lower()
    email = email[len("mailto:"):] if email.startswith("mailto:") else email
    match = _EMAIL_RE.match(email)
    if not match:
        raise Rejected(f"{raw!r} is not a plain email address")
    local, host = match.groups()
    if is_free_mail(host):
        raise Rejected(f"{email} is a free-mail address; only the company's own domain is accepted")
    if domains.registrable_domain(host) != registrable:
        raise Rejected(f"{email} is not on the company's domain {registrable}")
    if not role_local_part(local, _company_labels(name, registrable)):
        raise Rejected(f"{email} is not a hiring role address (careers@, jobs@, hr@ ...); "
                       "personal addresses are never stored")
    return email


# ---------------------------------------------------------------------- URLs


def _url_names_company(host: str, path: str, suffix: str, name: str, labels: set[str]) -> bool:
    """True when an ATS URL's subdomain or first path parts name the company (jobs.lever.co/acme)."""
    sub = host[: -len(suffix)].rstrip(".")
    parts = [p for p in sub.split(".") if p] + [p for p in path.split("/") if p][:2]
    cleaned = {re.sub(r"[^a-z0-9]", "", part.lower()) for part in parts}
    return any(part in labels or domains.label_matches_company(part, name, career_suffixes=True)
               for part in cleaned if part)


def check_page_url(field: str, url: str, name: str, registrable: str) -> str:
    """``url`` must be on the company's own domain or its public ATS careers page."""
    if len(url) > URL_MAX or not re.match(r"^https?://\S+$", url, re.IGNORECASE):
        raise Rejected(f"{field} must be an http(s) URL")
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host and domains.registrable_domain(host) == registrable:
        return url
    suffix = _on_suffix(host, ATS_SUFFIXES)
    if suffix and _url_names_company(host, parts.path, suffix, name, _company_labels(name, registrable)):
        return url
    raise Rejected(f"{field} must be on {registrable} or the company's own ATS careers page, not {host or url}")


# -------------------------------------------------------------------- record


def check_record(raw) -> dict:
    """Return the cleaned record ``{"company": {...}, "email", "source_url"}`` or raise Rejected."""
    if not isinstance(raw, dict):
        raise Rejected("each record must be an object with company, website, email and source_url")
    personal = sorted(key for key in raw if str(key).strip().lower() in PERSONAL_KEYS and _text(raw[key]))
    if personal:
        raise Rejected(f"personal data field(s) {', '.join(personal)} are never stored")
    name = _check_free_text("name", _pick(raw, "name"))
    if not name:
        raise Rejected("company name is missing")
    registrable = company_domain(_pick(raw, "website"), _pick(raw, "domain"))
    email_text = _pick(raw, "email")
    if not email_text:
        raise Rejected("email is missing")
    source_url = _pick(raw, "source_url")
    if not source_url:
        raise Rejected("source_url is missing: every address needs the page that publishes it")
    email = check_email(email_text, name, registrable)
    source_url = check_page_url("source_url", source_url, name, registrable)
    careers_url = _pick(raw, "careers_url")
    if careers_url:
        careers_url = check_page_url("careers_url", careers_url, name, registrable)
    website = _pick(raw, "website") or f"https://{registrable}"
    if not re.match(r"^https?://", website, re.IGNORECASE):
        website = "https://" + website
    company = {"name": name, "domain": registrable, "website": website[:URL_MAX],
               "careers_url": careers_url or None}
    for field in ("industry", "size", "headquarters", "hiring_roles", "notes"):
        company[field] = _check_free_text(field, _pick(raw, field)) or None
    return {"company": company, "email": email, "source_url": source_url}


def peek(raw, field: str) -> str | None:
    """A field of a raw (possibly invalid) record, for reporting only."""
    if not isinstance(raw, dict):
        return None
    try:
        return _pick(raw, field)[:200] or None
    except Rejected:
        return None
