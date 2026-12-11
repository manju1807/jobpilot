"""Canonical candidate fact keys and provenance values: the one source of truth.

The profile writers (`extract`, `extension_backup`), the checklist and the scorers
(`scoring.jobfit`) import these names, so a fact written by `profile import-resume`
or `profile import-extension` is the fact job-fit reads.

The ``*_READ_KEYS`` tuples list the canonical key first, then older spellings that
earlier versions or hand-set facts may still use. Writers only ever use the
canonical key.
"""

from __future__ import annotations

# ------------------------------------------------------------------ provenance

PROVENANCES = ("user_confirmed", "resume_extracted", "source_verified", "ai_inferred", "unknown")
TRUSTED = ("user_confirmed", "resume_extracted", "source_verified")
PROTECTED = ("user_confirmed", "source_verified")

# ----------------------------------------------------------------- identity

NAME = "identity.name"
EMAIL = "contact.email"
PHONE = "contact.phone"
LINKEDIN = "links.linkedin"
GITHUB = "links.github"
PORTFOLIO = "links.portfolio"

# ----------------------------------------------------------------- location

CURRENT_CITY = "location.current_city"
CURRENT_STATE = "location.current_state"
COUNTRY = "location.country"
PREFERRED_LOCATIONS = "preferences.locations"
WORK_MODE = "preferences.work_mode"
WILLING_TO_RELOCATE = "preferences.willing_to_relocate"

# ----------------------------------------------------------- compensation

CURRENT_CTC_LPA = "compensation.current_ctc_lpa"
EXPECTED_CTC_LPA = "compensation.expected_ctc_lpa"
LPA_IN_RUPEES = 100_000  # 1 lakh per annum = INR 100,000 a year
LPA_CURRENCY = "INR"

# --------------------------------------------------------- notice, experience

NOTICE_PERIOD = "notice.period"
TOTAL_MONTHS = "experience.total_months"
RELEVANT_MONTHS = "experience.relevant_months"
EXPERIENCE_ENTRIES = "experience.entries"
CURRENT_COMPANY = "experience.current_company"
CURRENT_TITLE = "experience.current_title"
EDUCATION_ENTRIES = "education.entries"
SKILL_PREFIX = "skills."

# ------------------------------------------------- read order (canonical first)

EXPERIENCE_MONTH_READ_KEYS = (TOTAL_MONTHS, "experience.months")
EXPERIENCE_YEAR_READ_KEYS = ("experience.total_years", "experience.years")
LOCATION_READ_KEYS = (CURRENT_CITY, "location.current", "location", "location.city",
                      "contact.location", "personal.location")
PREFERRED_READ_KEYS = (PREFERRED_LOCATIONS, "location.preferred", "preferences.location")
WORK_MODE_READ_KEYS = (WORK_MODE, "preferences.remote", "location.remote_ok", "preferences.remote_ok")
RELOCATE_READ_KEYS = (WILLING_TO_RELOCATE, "location.relocate", "preferences.relocate",
                      "location.willing_to_relocate")
SALARY_LPA_READ_KEYS = (EXPECTED_CTC_LPA,)
SALARY_READ_KEYS = ("salary.expected_min", "salary.expected", "salary.expected_ctc",
                    "compensation.expected", "ctc.expected")
CURRENCY_READ_KEYS = ("salary.currency", "compensation.currency")
NOTICE_READ_KEYS = (NOTICE_PERIOD, "notice.days", "notice_period.days", "availability.notice_days",
                    "notice.period_days", "notice_period")
