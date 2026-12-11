"""scoring/resume.py: the 100-point rubric (architecture.md section 12)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from jobpilot.output import ValidationError
from jobpilot.scoring import jdmatch
from jobpilot.scoring import resume as scoring

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 1)


def _text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _score(name: str, **kwargs) -> dict:
    return scoring.score_resume(_text(name), today=TODAY, **kwargs)


def _check(result: dict, check_id: str) -> dict:
    return next(c for c in result["checks"] if c["id"] == check_id)


def test_category_maxima_sum_to_100():
    assert sum(points for _, _, points in scoring.CATEGORIES) == 100


def test_strong_resume_scores_high_without_jd():
    result = _score("resume_basic.md")
    assert result["max_points"] == 80 and not result["jd_included"]
    assert result["gate"]["passed"]
    assert result["total"] >= 85
    assert result["band"] in ("excellent", "strong")
    assert sum(c["max"] for c in result["categories"]) == 80
    assert all(c["id"] != "jd" for c in result["categories"])


def test_every_check_has_points_within_max_and_fix_when_failed():
    for name in ("resume_basic.md", "resume_weak.md", "resume_fresher.md"):
        result = _score(name)
        for check in result["checks"]:
            assert 0 <= check["points"] <= check["max"]
            assert check["passed"] or check["fix"], check


def test_weak_resume_scores_low_and_flags_problems():
    result = _score("resume_weak.md")
    assert result["total"] < 50
    assert result["band"] == "needs major rework"
    failing = {c["id"] for c in result["checks"] if not c["passed"]}
    assert {"B3", "B4", "C3", "D1", "D2", "D5", "E2", "E3", "H1", "H2"} <= failing
    assert len(result["top_fixes"]) == 5
    gains = [f["gain"] for f in result["top_fixes"]]
    assert gains == sorted(gains, reverse=True)


def test_fixes_never_contain_invented_numbers():
    result = _score("resume_weak.md")
    d1 = _check(result, "D1")
    assert "[X%]" in d1["fix"] and "Never invent" in d1["fix"]


def test_fresher_rules():
    result = _score("resume_fresher.md")
    assert result["seniority"] == "fresher"
    assert _check(result, "B3")["passed"]
    assert _check(result, "G1")["passed"]
    assert _check(result, "D1")["passed"]


def test_seniority_bands():
    assert scoring.seniority_for(0) == "fresher"
    assert scoring.seniority_for(36) == "mid"
    assert scoring.seniority_for(61) == "senior"


def test_short_text_fails_gate_and_caps_at_40():
    result = scoring.score_resume("Jane Doe\njane@example.com\n## Skills\nPython", today=TODAY)
    assert not result["gate"]["passed"]
    assert result["total"] <= 40
    assert result["top_fixes"][0]["id"] == "GATE"


@dataclass(frozen=True)
class FakeDoc:
    kind: str = "docx"
    pages: int | None = None
    header_footer_text: str = ""
    tables: int = 0
    images: int = 0
    image_only: bool = False


def test_contact_only_in_header_caps_score():
    text = _text("resume_basic.md").replace("meera.kulkarni@example.com", "").replace("+91 90000 11111", "")
    doc = FakeDoc(header_footer_text="meera.kulkarni@example.com | +91 90000 11111")
    result = scoring.score_resume(text, document=doc, today=TODAY)
    assert not result["gate"]["passed"]
    assert result["capped"] and result["total"] == 40
    assert any("header/footer" in reason for reason in result["gate"]["reasons"])


def test_image_only_and_layout_problems():
    result = scoring.score_resume(_text("resume_basic.md"), document=FakeDoc(tables=2, images=1, image_only=True),
                                  today=TODAY)
    assert not result["gate"]["passed"]
    assert not _check(result, "A5")["passed"]
    assert not _check(result, "A1")["passed"]


def test_markdown_table_is_a_layout_risk():
    text = _text("resume_basic.md") + "\n| Skill | Level |\n|---|---|\n| React | 5 |\n"
    assert not _check(scoring.score_resume(text, today=TODAY), "A5")["passed"]


def test_pdf_page_count_beyond_limit_fails_length():
    result = scoring.score_resume(_text("resume_fresher.md"), document=FakeDoc(kind="pdf", pages=3),
                                  today=TODAY)
    assert _check(result, "B1")["points"] == 0


def test_jd_match_included_with_jd():
    jd = jdmatch.extract_terms(_text("jd_frontend.md"))
    result = _score("resume_basic.md", jd=jd)
    assert result["max_points"] == 100 and result["jd_included"]
    f1 = _check(result, "F1")
    assert f1["max"] == 20
    assert f1["points"] == pytest.approx(20 * result["jd_match"]["score"] / 100, abs=0.1)
    assert any(c["id"] == "jd" for c in result["categories"])


def test_judgments_override_provisional_scores():
    result = _score("resume_basic.md", judgments={"D3": {"score": 2, "note": "vague", "fix": "Add the outcome"},
                                                  "language_polish": 3, "H2": 1.5})
    d3 = _check(result, "D3")
    assert d3["judged"] and not d3["provisional"] and d3["points"] == 2
    assert d3["fix"] == "Add the outcome" and d3["detail"] == "vague"
    assert _check(result, "H1")["passed"]
    assert result["judgments_pending"] == []


def test_without_judgments_three_checks_are_pending():
    assert _score("resume_basic.md")["judgments_pending"] == ["D3", "H1", "H2"]


@pytest.mark.parametrize("bad", [
    {"D3": 6}, {"D3": -1}, {"H1": "high"}, {"D1": 3}, {"H2": True}, ["D3"],
])
def test_invalid_judgments_raise(bad):
    with pytest.raises(ValidationError):
        scoring.normalise_judgments(bad)


def test_band_thresholds():
    assert scoring.band_for(95) == "excellent"
    assert scoring.band_for(85) == "strong"
    assert scoring.band_for(70) == "needs targeted fixes"
    assert scoring.band_for(10) == "needs major rework"


@pytest.mark.parametrize("bullet,expected", [
    ("Cut load time by 40%", True), ("Served 1,200 users", True), ("Joined in 2021", False),
    ("Doubled weekly signups", True), ("Built the login page", False), ("Saved $3k per month", True),
])
def test_has_metric(bullet, expected):
    assert scoring.has_metric(bullet) is expected


@pytest.mark.parametrize("bullet,expected", [
    ("Built a dashboard", True), ("Containerised the API", True), ("Responsible for builds", False),
    ("Worked on bugs", False), ("Helped the team", False), ("The service was fast", False),
])
def test_is_verb_first(bullet, expected):
    assert scoring.is_verb_first(bullet) is expected


def test_no_bullets_gives_zero_impact():
    text = "Jane Doe\njane@example.com | +1 555 010 0100\n## Experience\nEngineer at Acme, 2020 - 2022\n" * 5
    result = scoring.score_resume(text, today=TODAY)
    impact = next(c for c in result["categories"] if c["id"] == "impact")
    assert impact["points"] == 0


def test_work_email_detected():
    assert scoring._is_work_email("a.b@northwindsoft.example", "Northwind Soft")
    assert not scoring._is_work_email("a.b@gmail.com", "Northwind Soft")
    assert not scoring._is_work_email(None, "Northwind Soft")
