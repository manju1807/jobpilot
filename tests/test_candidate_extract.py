"""profile/sections.py and profile/extract.py: resume text -> facts."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from jobpilot.profile import extract, sections

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 1)


def _facts(name: str) -> dict:
    return extract.extract_facts((FIXTURES / name).read_text(encoding="utf-8"), today=TODAY)


def test_contact_and_links_from_basic_resume():
    facts = _facts("resume_basic.md")
    assert facts["identity.name"] == "Meera Kulkarni"
    assert facts["contact.email"] == "meera.kulkarni@example.com"
    assert facts["contact.phone"] == "+91 90000 11111"
    assert facts["location.current_city"] == "Pune, Maharashtra"
    assert facts["links.linkedin"] == "https://linkedin.com/in/meera-kulkarni-example"
    assert facts["links.github"] == "https://github.com/meera-k-example"
    assert facts["links.portfolio"] == "https://meerak.dev"


def test_skills_use_synonyms_and_record_evidence():
    facts = _facts("resume_basic.md")
    assert facts["skills.react"] == {"name": "react", "where": "bullets"}
    assert facts["skills.nodejs"]["name"] == "node.js"
    assert facts["skills.redux"]["where"] == "skills"
    assert "skills.communication" not in facts


def test_experience_entries_and_total_months():
    facts = _facts("resume_basic.md")
    entries = facts["experience.entries"]
    assert entries[0] == {"title": "Software Engineer", "company": "Lumen Ledger Labs",
                          "start": "2022-01", "end": None, "current": True, "months": 60}
    assert entries[1]["company"] == "Brightfield Analytics"
    assert entries[1]["months"] == 18
    assert facts["experience.total_months"] == 78
    assert facts["experience.current_company"] == "Lumen Ledger Labs"


def test_education_entry():
    facts = _facts("resume_basic.md")
    assert facts["education.highest_degree"] == "Bachelor's"
    entry = facts["education.entries"][0]
    assert entry["institution"] == "Deccan Institute of Technology"
    assert entry["year"] == "2020"
    assert entry["field"] == "Computer Science"
    assert (entry["score_type"], entry["score_value"], entry["cgpa_scale"]) == ("CGPA", "8.4", "10")


def test_fresher_without_current_role():
    facts = _facts("resume_fresher.md")
    assert facts["experience.total_months"] == 3
    assert "experience.current_title" not in facts
    assert facts["experience.latest_title"] == "Data Analyst Intern"
    assert "links.portfolio" not in facts


def test_empty_text_gives_no_facts():
    assert extract.extract_facts("") == {}


@pytest.mark.parametrize("name,slug", [
    ("node.js", "nodejs"), ("c++", "cpp"), ("c#", "csharp"), (".net", "dotnet"),
    ("ci/cd", "ci_cd"), ("github actions", "github_actions"),
])
def test_skill_slug(name, slug):
    assert extract.skill_slug(name) == slug


def test_phone_ignores_year_ranges_and_short_numbers():
    assert extract.find_phone("Worked 2019 - 2021 on 12345") is None
    assert extract.find_phone("Call (+1) 555 010 0199") is not None


def test_node_js_is_not_a_portfolio_link():
    links = extract.find_links("Skills: Node.js, Vue.js, Next.js\nalex@example.com")
    assert "links.portfolio" not in links


@pytest.mark.parametrize("token,expected", [
    ("Jan 2022", date(2022, 1, 1)), ("Sept 2021", date(2021, 9, 1)), ("03/2020", date(2020, 3, 1)),
    ("2020-07", date(2020, 7, 1)), ("2019", date(2019, 1, 1)), ("13/2020", None),
])
def test_parse_date(token, expected):
    assert sections.parse_date(token) == expected


def test_parse_year_end_is_december():
    assert sections.parse_date("2019", end=True) == date(2019, 12, 1)


def test_find_range_present_and_reversed():
    found = sections.find_range("Engineer | Jan 2024 - Present", today=TODAY)
    assert found["current"] and found["months"] == 36
    assert sections.find_range("2023 - 2021") is None


def test_total_months_merges_overlaps():
    ranges = [(date(2020, 1, 1), date(2020, 12, 1)), (date(2020, 6, 1), date(2021, 5, 1))]
    assert sections.total_months(ranges) == 17


def test_parse_sections_and_unknown_headings():
    parsed = sections.parse("Name\n## Work Experience\n- Did x\n## My Journey\ntext\n## Skills\nPython")
    assert parsed.order() == ["experience", "skills"]
    assert parsed.preamble == ("Name",)
    assert "My Journey" in parsed.headings


def test_split_title_company_variants():
    assert sections.split_title_company("Backend Developer at Orbit Labs", None) == \
        ("Backend Developer", "Orbit Labs")
    assert sections.split_title_company("Acme Corp - Data Analyst", None) == ("Data Analyst", "Acme Corp")
