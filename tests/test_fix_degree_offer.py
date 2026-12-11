"""M13 degree context for "master" and L7 PF wage-ceiling note."""

from __future__ import annotations

import pytest

from jobpilot.scoring import jdmatch
from jobpilot.scoring import offer as offer_scoring


@pytest.mark.parametrize("text, level", [
    ("Master's degree in Computer Science", 3),
    ("Masters in Computer Science", 3),
    ("Master of Science (Data)", 3),
    ("Bachelor's or Master's in CS", 3),
    ("Master's preferred", 3),
    ("Master in Data Science, 2019", 3),
    ("masters' degree", 3),
    ("MBA from a top school", 3),
    ("Certified Scrum Master", None),
    ("Scrum Master's responsibilities", None),
    ("master data management with Informatica", None),
    ("merge to the master branch", None),
    ("master the craft of testing", None),
    ("a master in negotiation", None),
    ("B.Tech in Computer Science; Scrum Master", 2),
])
def test_master_needs_a_degree_context(text, level):
    assert jdmatch.degree_level(text) == level


def test_scrum_master_resume_does_not_meet_a_masters_requirement():
    m, where = jdmatch.match_education("Master's degree in Computer Science",
                                       "B.Tech Computer Science\nCertified Scrum Master")
    assert (m, where) == (jdmatch.M_ABSENT, "absent")


def test_india_comparison_notes_the_pf_wage_ceiling():
    report = offer_scoring.compare([{"id": 1, "company": "Acme", "fixed": 1_800_000, "variable": 0,
                                     "currency": "INR"}], region="india")
    assert any("15,000" in note and "PF" in note for note in report["notes"])
