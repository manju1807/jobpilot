"""H1/M1/M5: job-fit reads the fact keys the profile writes (profile/keys.py)."""

from __future__ import annotations

import pytest

from conftest import REPO_ROOT
from jobpilot.profile import extension_backup, extract, keys
from jobpilot.scoring import jobfit

FIXTURES = REPO_ROOT / "tests" / "fixtures"
RESUME = FIXTURES / "resume_basic.md"
BACKUP = FIXTURES / "extension_backup_v2.json"

JD = """Senior Software Engineer
Company: Lumen Ledger Labs
Location: Pune, Maharashtra, India
Experience: 3-6 years
Salary: 16-22 LPA

We are hiring a senior engineer to build React and TypeScript applications with Node.js
services and PostgreSQL. Notice period up to 30 days. You will own features end to end,
review code and mentor two junior engineers. Requirements: React, TypeScript, Node.js.
"""


def trusted(**values) -> dict:
    return {key: {"value": value, "provenance": "user_confirmed"} for key, value in values.items()}


def _fact_map(cli) -> dict:
    rows = cli("profile", "show", "--json").json["data"]["facts"]
    return {row["key"]: {"value": row["value"], "provenance": row["provenance"]} for row in rows}


def test_imported_profile_scores_location_salary_and_notice(initialised, cli, tmp_path):
    assert cli("profile", "import-resume", str(RESUME)).code == 0
    assert cli("profile", "import-extension", str(BACKUP)).code == 0
    jd = tmp_path / "jd.md"
    jd.write_text(JD, encoding="utf-8")
    assert cli("job", "add", "--text", str(jd), "--json").code == 0
    result = cli("job", "assess", "1", "--dry-run", "--json")
    assert result.code == 0, result.out
    components = result.json["data"]["components"]
    for name in ("location", "salary", "notice"):
        assert components[name]["score"] is not None, (name, components[name])
        assert components[name]["used"] != jobfit.MISSING_SCORE, (name, components[name])
    assert components["location"]["score"] == 100.0  # Pune matches Pune
    assert components["salary"]["score"] == 100.0  # 22 LPA offered >= 18 LPA expected
    assert components["notice"]["score"] == 100.0  # 30 days within 30


def test_writers_use_the_canonical_keys():
    facts, _ = extension_backup.backup_to_facts(
        __import__("json").loads(BACKUP.read_text(encoding="utf-8")))
    for key in (keys.CURRENT_CITY, keys.EXPECTED_CTC_LPA, keys.NOTICE_PERIOD, keys.WORK_MODE,
                keys.WILLING_TO_RELOCATE, keys.PREFERRED_LOCATIONS):
        assert key in facts, key
    resume_facts = extract.extract_facts(RESUME.read_text(encoding="utf-8"))
    assert resume_facts[keys.CURRENT_CITY]
    for key in (keys.CURRENT_CITY, keys.EXPECTED_CTC_LPA, keys.NOTICE_PERIOD, keys.WILLING_TO_RELOCATE):
        assert key == jobfit.fact({key: {"value": "x"}}, _read_keys_for(key))[1]


def _read_keys_for(key: str) -> tuple:
    for group in (jobfit.LOCATION_KEYS, jobfit.SALARY_KEYS, jobfit.NOTICE_KEYS, jobfit.RELOCATE_KEYS):
        if key in group:
            assert group[0] == key  # canonical first
            return group
    raise AssertionError(f"{key} is not read by jobfit")


@pytest.mark.parametrize("value", [18, 18.0, "18", "18 LPA"])
def test_expected_ctc_lpa_is_converted_to_rupees(value):
    amount, currency, key = jobfit.expected_salary(trusted(**{keys.EXPECTED_CTC_LPA: value}), "INR")
    assert (amount, currency, key) == (1_800_000, "INR", keys.EXPECTED_CTC_LPA)


def test_integer_lpa_no_longer_reads_as_rupees():
    job = {"salary_min": 1_000_000, "salary_max": 1_200_000, "currency": "INR"}
    component = jobfit.salary_component(job, trusted(**{keys.EXPECTED_CTC_LPA: 18}))
    assert component["score"] < 50  # 12 LPA offered vs 18 LPA expected


def test_legacy_salary_aliases_still_read():
    amount, _, key = jobfit.expected_salary(trusted(**{"salary.expected": "28 LPA"}), "INR")
    assert key == "salary.expected" and amount == 2_800_000


@pytest.mark.parametrize("value, days", [
    ("30", 30), (30, 30), ("30 days", 30), ("2 months", 60), ("immediate", 0), ("Immediate joiner", 0),
    ("6 weeks", 42), (True, None),
])
def test_notice_period_values(value, days):
    assert jobfit.notice_days(value) == days


def test_skill_facts_use_the_stored_name():
    facts = {"skills.cpp": {"value": {"name": "C++", "where": "skills"}, "provenance": "resume_extracted"},
             "skills.nodejs": {"value": {"name": "Node.js"}, "provenance": "user_confirmed"},
             "skills.legacy_slug": {"value": True, "provenance": "user_confirmed"},
             "skills.guess": {"value": {"name": "Rust"}, "provenance": "ai_inferred"}}
    assert sorted(jobfit.skill_facts(facts)) == ["C++", "Node.js", "legacy slug"]


@pytest.mark.parametrize("candidate, job_location, score", [
    ("Pune, India", "Delhi, India", jobfit.MISMATCH_SCORE),
    ("Pune, Maharashtra", "Mumbai, Maharashtra", jobfit.MISMATCH_SCORE),
    ("Pune", "Pune (Hybrid)", 100.0),
    ("Bangalore", "Bengaluru, Karnataka", 100.0),
    ("Indore", "Bengaluru, India", jobfit.MISMATCH_SCORE),
    ("Delhi", "New Delhi", 100.0),
    ("Panaji, Goa", "Margao, Goa", jobfit.MISMATCH_SCORE),  # same state is not a match
])
def test_location_matches_whole_city_tokens(candidate, job_location, score):
    facts = trusted(**{keys.CURRENT_CITY: candidate})
    assert jobfit.location_component({"location": job_location}, facts)["used"] == score


def test_relocate_and_work_mode_use_the_canonical_keys():
    job = {"location": "Chennai"}
    relocating = trusted(**{keys.CURRENT_CITY: "Pune", keys.WILLING_TO_RELOCATE: True})
    assert jobfit.location_component(job, relocating)["used"] == jobfit.RELOCATE_SCORE
    remote = trusted(**{keys.CURRENT_CITY: "Pune", keys.WORK_MODE: "Remote"})
    assert "prefers remote" in jobfit.location_component(job, remote)["detail"]
    hybrid = trusted(**{keys.CURRENT_CITY: "Pune", keys.WORK_MODE: "Hybrid"})
    assert "prefers remote" not in jobfit.location_component(job, hybrid)["detail"]
