"""JD parsers: salary, experience, posted date, notice, remote, labels and HTML."""

from __future__ import annotations

from datetime import date

import pytest

from jobpilot.jobs import parse

TODAY = date(2026, 12, 11)


@pytest.mark.parametrize(
    "text, low, high, currency, period",
    [
        ("Salary: 12-18 LPA", 1_200_000, 1_800_000, "INR", "year"),
        ("Salary: 5 - 7.5 LPA", 500_000, 750_000, "INR", "year"),
        ("CTC: ₹ 12,00,000 - 18,00,000 per annum", 1_200_000, 1_800_000, "INR", "year"),
        ("Package: 15L - 25L", 1_500_000, 2_500_000, "INR", "year"),
        ("Salary: 12 - 18 Lacs PA", 1_200_000, 1_800_000, "INR", "year"),
        ("Salary: 8 Lacs P.A.", 800_000, 800_000, "INR", "year"),
        ("CTC 18-22 lakhs", 1_800_000, 2_200_000, "INR", "year"),
        ("Salary: 1.2 Cr", 12_000_000, 12_000_000, "INR", "year"),
        ("Stipend: Rs. 25,000 per month", 300_000, 300_000, "INR", "month"),
        ("Salary: ₹40k-60k/month", 480_000, 720_000, "INR", "month"),
        ("Salary: INR 35,000", 420_000, 420_000, "INR", "month"),
        ("Pay range: $120k-$150k", 120_000, 150_000, "USD", "year"),
        ("Compensation: $120,000 – $150,000 per year", 120_000, 150_000, "USD", "year"),
        ("Salary: USD 120,000 to 150,000", 120_000, 150_000, "USD", "year"),
        ("Salary: €60.000-€75.000", 60_000, 75_000, "EUR", "year"),
        ("Pay: £50k", 50_000, 50_000, "GBP", "year"),
        ("Pay: $45/hour", 93_600, 93_600, "USD", "hour"),
        ("We pay CA$90k - 110k annually", 90_000, 110_000, "CAD", "year"),
        ("Salary: up to 18 LPA", None, 1_800_000, "INR", "year"),
        ("Salary: from $90,000", 90_000, None, "USD", "year"),
        ("Salary: 18 - 12 LPA", 1_200_000, 1_800_000, "INR", "year"),
    ],
)
def test_parse_salary_formats(text, low, high, currency, period):
    result = parse.parse_salary(text)
    assert result["salary_min"] == low
    assert result["salary_max"] == high
    assert result["currency"] == currency
    assert result["period"] == period


def test_salary_not_disclosed_keeps_text_only():
    result = parse.parse_salary("Salary: Not disclosed")
    assert result["salary_text"] == "Not disclosed"
    assert result["salary_min"] is None and result["salary_max"] is None and result["currency"] is None


def test_salary_absent():
    assert parse.parse_salary("We build tools for teams.")["salary_text"] is None


def test_salary_conflict_reported():
    result = parse.parse_salary("Salary: 12-18 LPA\nThe budget is CTC up to 8 LPA, fixed.")
    assert result["salary_min"] == 1_200_000
    assert result["conflicts"] == ["The budget is CTC up to 8 LPA, fixed."]


def test_salary_agreeing_mentions_are_not_conflicts():
    result = parse.parse_salary("Salary: 12-18 LPA\nCTC 15 LPA for strong candidates")
    assert result["conflicts"] == []


def test_fee_lines_are_not_salary():
    result = parse.parse_salary("Pay the registration fee of Rs 1,499 to confirm.\nSalary: 3 LPA")
    assert result["salary_min"] == 300_000 and result["conflicts"] == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Experience: 2-5 Yrs", (2.0, 5.0)),
        ("Exp: 5 - 8 years", (5.0, 8.0)),
        ("5–8 yrs", (5.0, 8.0)),
        ("2 to 4 years experience", (2.0, 4.0)),
        ("3+ years of experience", (3.0, None)),
        ("Minimum 4 years", (4.0, None)),
        ("at least 2 years in Python", (2.0, None)),
        ("up to 2 years of experience", (0.0, 2.0)),
        ("12+ months of experience", (1.0, None)),
        ("6 months experience", (0.5, None)),
        ("5 years of experience in data", (5.0, None)),
        ("Freshers welcome", (0.0, 1.0)),
        ("Experience: 0-1 years", (0.0, 1.0)),
        ("Notice period 1-3 months", (None, None)),
        ("We have been building for over 10 years.", (None, None)),
        ("No experience info here.", (None, None)),
    ],
)
def test_parse_experience(text, expected):
    assert parse.parse_experience(text) == expected


def test_experience_label_wins_over_body():
    text = "Experience: 4-6 years\nOur founders have 20+ years of experience."
    assert parse.parse_experience(text) == (4.0, 6.0)


@pytest.mark.parametrize(
    "text, posted_text, posted_at",
    [
        ("Posted: 3 days ago", "3 days ago", "2026-12-08"),
        ("Posted 2 weeks ago", "2 weeks ago", "2026-11-27"),
        ("Posted: 30+ days ago", "30+ days ago", "2026-11-11"),
        ("Posted: 1 month ago", "1 month ago", "2026-11-11"),
        ("Posted on 12 Nov 2026", "12 Nov 2026", "2026-11-12"),
        ("Posted Nov 5, 2026", "Nov 5, 2026", "2026-11-05"),
        ("Date posted: 2026-11-30", "2026-11-30", "2026-11-30"),
        ("Posted: Just now", "Just now", "2026-12-11"),
        ("Posted: Today", "Today", "2026-12-11"),
        ("Posted: yesterday", "yesterday", "2026-12-10"),
        ("Posted: 5 hours ago", "5 hours ago", "2026-12-11"),
        ("Posted: sometime", "sometime", None),
    ],
)
def test_parse_posted(text, posted_text, posted_at):
    assert parse.parse_posted(text, TODAY) == (posted_text, posted_at)


def test_parse_posted_absent():
    assert parse.parse_posted("No date here", TODAY) == (None, None)


def test_invalid_absolute_date_is_ignored():
    assert parse.posted_date("31 Feb 2026", TODAY) is None


@pytest.mark.parametrize(
    "text, days",
    [
        ("Immediate joiners preferred", 0),
        ("Notice period: up to 30 days", 30),
        ("Immediate to 15 days joiners", 15),
        ("Should join within 2 weeks", 14),
        ("notice period of 60-90 days acceptable", 90),
        ("Notice period: 2 months", 60),
        ("Nothing about joining", None),
    ],
)
def test_parse_notice_requirement(text, days):
    assert parse.parse_notice_requirement(text) == days


@pytest.mark.parametrize(
    "text, location, expected",
    [
        ("Workplace: Remote", None, 1),
        ("This is a fully remote role.", None, 1),
        ("Work from home allowed", None, 1),
        ("Hybrid, 3 days in office", None, 0),
        ("Work mode: On-site", None, 0),
        ("Great team", "Remote - India", 1),
        ("Great team", "Pune", None),
    ],
)
def test_parse_remote(text, location, expected):
    assert parse.parse_remote(text, location) == expected


def test_labelled_fields():
    text = "Job Title: Data Engineer\nCompany: Example Corp\nLocation: Pune, India\n\nWe build things."
    assert parse.parse_title(text) == "Data Engineer"
    assert parse.parse_company(text) == "Example Corp"
    assert parse.parse_location(text) == "Pune, India"


def test_title_and_company_from_at_line():
    text = "Backend Engineer at Corvane Health\n\nWe build software."
    assert parse.parse_title(text) == "Backend Engineer"
    assert parse.parse_company(text) == "Corvane Health"


def test_company_from_about_heading():
    text = "Senior Analyst\n\nAbout Brightloom\nWe forecast demand.\n\nAbout the role\nStuff."
    assert parse.parse_company(text) == "Brightloom"


def test_html_to_text_strips_scripts_and_keeps_lists():
    markup = ("<html><head><style>p{}</style></head><body><h1>Engineer</h1><p>We &amp; you</p>"
              "<ul><li>React</li><li>SQL</li></ul><script>alert(1)</script></body></html>")
    text = parse.html_to_text(markup)
    assert "alert" not in text and "p{}" not in text
    assert "Engineer" in text and "We & you" in text and "- React" in text and "- SQL" in text


def test_unescape_then_strip_greenhouse_content():
    escaped = "&lt;p&gt;Use &lt;strong&gt;Go&lt;/strong&gt;&lt;/p&gt;"
    assert parse.html_to_text(parse.unescape_html(escaped)) == "Use Go"


def test_parse_job_text_collects_fields_and_warnings():
    text = ("Job Title: QA Engineer\nCompany: Example QA Ltd\nLocation: Hyderabad\nExperience: 2-5 Yrs\n"
            "Salary: 12-18 LPA\nPosted: 2 days ago\nLater: CTC up to 8 LPA only.")
    result = parse.parse_job_text(text, TODAY)
    fields = result["fields"]
    assert fields["title"] == "QA Engineer" and fields["company"] == "Example QA Ltd"
    assert (fields["exp_min"], fields["exp_max"]) == (2.0, 5.0)
    assert fields["salary_max"] == 1_800_000 and fields["posted_at"] == "2026-12-09"
    assert result["warnings"] and "8 LPA" in result["warnings"][0]
