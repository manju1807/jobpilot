"""Dedup keys, title similarity and near-duplicate grouping."""

from __future__ import annotations

import pytest

from jobpilot.jobs import dedup


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Lumenridge Fintech Pvt. Ltd.", "lumenridge fintech"),
        ("Lumenridge Fintech Private Limited", "lumenridge fintech"),
        ("Example Corp, Inc.", "example"),
        ("Example LLC", "example"),
        (None, ""),
    ],
)
def test_normalise_company(raw, expected):
    assert dedup.normalise_company(raw) == expected


def test_normalise_title_folds_abbreviations():
    assert dedup.normalise_title("Sr. Front-End Developer") == "senior frontend developer"
    assert dedup.normalise_title("Full Stack Engineer (Node)") == "fullstack engineer node"


def test_dedup_key_matches_variants():
    one = dedup.dedup_key("Lumenridge Fintech", "Senior Frontend Engineer", "Gurugram, Haryana")
    two = dedup.dedup_key("Lumenridge Fintech Pvt Ltd", "Sr. Front End Engineer", "Gurugram")
    assert one == two == "lumenridge fintech|senior frontend engineer|gurugram"


def test_jd_hash_ignores_case_and_spacing():
    assert dedup.jd_hash("Hello   World\n") == dedup.jd_hash("hello world")
    assert dedup.jd_hash("  ") is None


@pytest.mark.parametrize(
    "one, two, similar",
    [
        ("Senior Frontend Engineer", "Sr. Front-End Developer", True),
        ("Senior Frontend Engineer", "Senior Frontend Engineer - React", True),
        ("Backend Engineer", "Backend Developer", True),
        ("Senior Frontend Engineer", "Junior Frontend Engineer", False),
        ("Senior Frontend Engineer", "Frontend Engineer", False),
        ("Data Analyst", "Data Engineer", False),
        ("", "Data Engineer", False),
    ],
)
def test_titles_similar(one, two, similar):
    assert dedup.titles_similar(one, two) is similar


def _row(job_id, company, title, location, first_seen):
    return {"id": job_id, "company": company, "title": title, "location": location, "first_seen": first_seen}


def test_find_duplicates_keeps_oldest():
    rows = [
        _row(3, "Lumenridge Fintech Pvt Ltd", "Sr. Front-End Developer", "Gurugram", "2026-12-02T00:00:00Z"),
        _row(2, "Lumenridge Fintech", "Senior Frontend Engineer", "Gurugram, Haryana", "2026-12-01T00:00:00Z"),
        _row(4, "Lumenridge Fintech", "Senior Frontend Engineer", "Pune", "2026-12-03T00:00:00Z"),
        _row(5, "Other Co", "Senior Frontend Engineer", "Gurugram", "2026-12-01T00:00:00Z"),
        _row(6, "Lumenridge Fintech", "Senior Frontend Engineer", None, "2026-12-04T00:00:00Z"),
    ]
    groups = dedup.find_duplicates(rows)
    assert len(groups) == 1
    assert groups[0]["keep"]["id"] == 2
    assert [row["id"] for row in groups[0]["duplicates"]] == [3, 6]


def test_find_duplicates_needs_company():
    rows = [_row(1, None, "Engineer", "Pune", "a"), _row(2, None, "Engineer", "Pune", "b")]
    assert dedup.find_duplicates(rows) == []
