"""Job-fit scoring with fixed numbers (architecture.md section 12)."""

from __future__ import annotations

import pytest

from jobpilot.scoring import jdmatch, jobfit

LONG_JD = "Requirements\n- React and TypeScript.\n- GraphQL.\n" + "Details about the product team. " * 25


def facts(**values):
    return {key.replace("__", "."): {"value": value, "provenance": "user_confirmed"} for key, value in values.items()}


def job(**overrides):
    base = {"id": 1, "title": "Frontend Engineer", "company": "Example Co", "location": "Pune",
            "remote": 0, "exp_min": 3.0, "exp_max": 6.0, "salary_min": 1_000_000, "salary_max": 1_800_000,
            "currency": "INR", "posted_at": "2026-12-01", "posted_text": "Posted 10 days ago",
            "jd_text": LONG_JD + "\nNotice period: up to 30 days"}
    base.update(overrides)
    return base


def test_weights_sum_to_one():
    assert sum(jobfit.WEIGHTS.values()) == pytest.approx(1.0)


def test_everything_missing_scores_fifty():
    result = jobfit.assess({"title": "Engineer", "jd_text": ""}, None, {})
    assert result["fit_score"] == 50.0
    assert result["fit_band"] == 3.0
    assert all(item["score"] is None and item["used"] == 50.0 for item in result["components"].values())
    assert result["confidence"] == 0.2


def test_fixed_numbers_without_resume():
    candidate = facts(experience__total_months=24, location__current="Mumbai",
                      salary__expected="20 LPA", notice__days=50)
    result = jobfit.assess(job(), None, candidate)
    parts = {name: item["used"] for name, item in result["components"].items()}
    # 1 year short -> 70; other city -> 20; 1.8 vs 2.0 LPA (10% short) -> 80; 20 days over -> 70.
    assert parts == {"jdmatch": 50.0, "experience": 70.0, "location": 20.0, "salary": 80.0, "notice": 70.0}
    assert result["fit_score"] == 55.0  # .55*50 + .15*70 + .1*20 + .1*80 + .1*70
    assert result["fit_band"] == 3.2  # 1 + round(55/25, 1)
    assert result["confidence"] == 1.0


def test_fixed_numbers_with_resume():
    resume = "Experience\n- Built apps in React and TypeScript with GraphQL.\n"
    candidate = facts(experience__total_months=48, location__current="Pune", salary__expected_min=1_500_000,
                      notice__days="30 days")
    result = jobfit.assess(job(), resume, candidate, resume_id=7)
    expected_jd = jdmatch.score(resume, {**jdmatch.extract_terms(job()["jd_text"]), "title": "Frontend Engineer"})["score"]
    assert result["components"]["jdmatch"]["used"] == expected_jd
    assert result["fit_score"] == round(0.55 * expected_jd + 0.45 * 100, 1)
    assert result["evidence"][0]["source"] == "db:resumes/7"
    assert {item["term"] for item in result["matched"]} >= {"react", "typescript", "graphql"}


@pytest.mark.parametrize(
    "score, band",
    [(0, 1.0), (10, 1.4), (50, 3.0), (74, 4.0), (76, 4.0), (88, 4.5), (100, 5.0), (120, 5.0)],
)
def test_fit_band(score, band):
    assert jobfit.fit_band(score) == band


@pytest.mark.parametrize(
    "years_months, low, high, expected",
    [(60, 4, 7, 100.0), (24, 3, 6, 70.0), (0, 4, None, 0.0), (120, 2, 4, 20.0), (96, 3, 6, 70.0), (60, None, None, None)],
)
def test_experience_component(years_months, low, high, expected):
    item = jobfit.experience_component(job(exp_min=low, exp_max=high), facts(experience__total_months=years_months))
    assert item["score"] == expected


def test_experience_from_years_fact():
    item = jobfit.experience_component(job(), facts(experience__total_years="5 years"))
    assert item["score"] == 100.0


def test_location_component_cases():
    assert jobfit.location_component(job(remote=1), {})["score"] == 100.0
    assert jobfit.location_component(job(location="Pune, MH"), facts(location__preferred=["Mumbai", "Pune"]))["score"] == 100.0
    assert jobfit.location_component(job(location="Delhi"), facts(location__current="Pune", location__relocate=True))["score"] == 70.0
    assert jobfit.location_component(job(location="Delhi"), facts(location__current="Pune"))["score"] == 20.0
    assert jobfit.location_component(job(location=None), facts(location__current="Pune"))["score"] is None


def test_salary_component_cases():
    assert jobfit.salary_component(job(), facts(salary__expected_min=1_500_000))["score"] == 100.0
    assert jobfit.salary_component(job(salary_max=900_000), facts(salary__expected="18 LPA"))["score"] == 0.0
    assert jobfit.salary_component(job(), facts(salary__expected=150000, salary__currency="USD"))["score"] is None
    assert jobfit.salary_component(job(salary_min=None, salary_max=None), facts(salary__expected=1))["score"] is None


@pytest.mark.parametrize(
    "value, days",
    [(30, 30), ("2 months", 60), ("3 weeks", 21), ("Immediate", 0), ("serving notice", 0), ("unknown", None)],
)
def test_notice_days(value, days):
    assert jobfit.notice_days(value) == days


def test_notice_component_unknown_requirement():
    item = jobfit.notice_component(job(jd_text="No notice info"), facts(notice__days=30))
    assert item["score"] is None and item["used"] == 50.0


def test_confidence_counts_fields():
    sparse = job(exp_min=None, exp_max=None, salary_min=None, salary_max=None, posted_at=None,
                 posted_text=None, jd_text="React")
    fields = jobfit.present_fields(sparse, jdmatch.extract_terms("React"))
    assert fields == {"required_skills": True, "experience_range": False, "location": True, "salary": False,
                      "jd_length": False, "company": True, "posted_date": False}
    assert jobfit.confidence(fields) == round(0.2 + 0.8 * 3 / 7, 3)


def test_profile_skills_count_as_skills_list():
    candidate = {"skills.graphql": {"value": True, "provenance": "user_confirmed"},
                 "skills.rust": {"value": True, "provenance": "ai_inferred"},
                 "skills": {"value": ["Docker"], "provenance": "resume_extracted"}}
    text = jobfit.resume_with_skills("Experience\n- Built React apps.", candidate)
    assert "graphql" in text and "Docker" in text and "rust" not in text
