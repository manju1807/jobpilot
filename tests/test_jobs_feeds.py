"""Greenhouse, Lever and Ashby feed adapters (urllib mocked; no network)."""

from __future__ import annotations

import pytest

from job_fakes import (
    ASHBY_PAYLOAD, ASHBY_URL, GREENHOUSE_PAYLOAD, GREENHOUSE_URL, LEVER_PAYLOAD, LEVER_URL, install_urlopen,
)
from jobpilot import __version__
from jobpilot.jobs import feeds, intake
from jobpilot.output import UsageError, ValidationError

JSON = "application/json"


def test_feed_urls_match_public_endpoints():
    assert feeds.feed_url("greenhouse", "examplegh") == GREENHOUSE_URL
    assert feeds.feed_url("lever", "examplelever") == LEVER_URL
    assert feeds.feed_url("ashby", "exampleashby") == ASHBY_URL


@pytest.mark.parametrize("board", ["", "../etc", "a b", "x?y=1", "a/b"])
def test_feed_rejects_bad_board_names(board):
    with pytest.raises(UsageError):
        feeds.feed_url("lever", board)


def test_feed_rejects_unknown_kind():
    with pytest.raises(UsageError):
        feeds.feed_url("workday", "x")


def test_greenhouse_normalised(monkeypatch):
    calls = install_urlopen(monkeypatch, {GREENHOUSE_URL: (GREENHOUSE_PAYLOAD, JSON)})
    loaded = feeds.load_feed("greenhouse", "examplegh", company="Example GH Inc")
    assert calls[0]["headers"]["User-agent"] == f"JobPilot/{__version__}"
    assert calls[0]["timeout"] == intake.FETCH_TIMEOUT_SECONDS
    job = loaded["jobs"][0]
    assert loaded["total"] == 2 and job["source"] == "greenhouse" and job["source_job_id"] == 4001
    assert job["company"] == "Example GH Inc" and job["location"] == "Remote - US" and job["remote"] == 1
    assert "<" not in job["jd_text"] and "PostgreSQL" in job["jd_text"]
    assert job["exp_min"] == 5.0 and (job["salary_min"], job["salary_max"], job["currency"]) == (150000, 180000, "USD")
    assert job["posted_at"] == "2026-12-05" and job["posted_text"].startswith("updated")
    assert job["dedup_key"] == "example gh|senior backend engineer|remote" and job["jd_hash"]


def test_lever_normalised(monkeypatch):
    install_urlopen(monkeypatch, {LEVER_URL: (LEVER_PAYLOAD, JSON)})
    jobs = feeds.load_feed("lever", "examplelever")["jobs"]
    data = jobs[0]
    assert data["company"] == "examplelever" and data["title"] == "Data Engineer" and data["remote"] == 0
    assert (data["salary_min"], data["salary_max"], data["currency"]) == (2_400_000, 3_000_000, "INR")
    assert data["posted_at"] == "2025-12-05" and "Spark" in data["jd_text"] and "Airflow" in data["jd_text"]
    assert (data["exp_min"], data["exp_max"]) == (3.0, 6.0)
    assert jobs[1]["remote"] == 1 and jobs[1]["salary_min"] is None


def test_ashby_normalised_and_unlisted_skipped(monkeypatch):
    install_urlopen(monkeypatch, {ASHBY_URL: (ASHBY_PAYLOAD, JSON)})
    loaded = feeds.load_feed("ashby", "exampleashby")
    titles = [job["title"] for job in loaded["jobs"]]
    assert titles == ["Frontend Engineer", "Remote Writer"]
    first, second = loaded["jobs"]
    assert (first["salary_min"], first["salary_max"], first["currency"]) == (110000, 130000, "CAD")
    assert first["remote"] == 0 and first["posted_at"] == "2026-11-28" and first["source_job_id"] == "ash-1"
    assert second["remote"] == 1 and second["source_job_id"] == "https://jobs.ashbyhq.com/exampleashby/ash-3"
    assert second["jd_text"] == "Write docs."


def test_filter_and_limit(monkeypatch):
    install_urlopen(monkeypatch, {GREENHOUSE_URL: (GREENHOUSE_PAYLOAD, JSON)})
    assert [j["title"] for j in feeds.load_feed("greenhouse", "examplegh", keyword="backend")["jobs"]] == [
        "Senior Backend Engineer"]
    assert len(feeds.load_feed("greenhouse", "examplegh", keyword="designer, backend")["jobs"]) == 2
    assert len(feeds.load_feed("greenhouse", "examplegh", keyword="berlin")["jobs"]) == 1
    assert len(feeds.load_feed("greenhouse", "examplegh", limit=1)["jobs"]) == 1


def test_bad_payload_shapes(monkeypatch):
    install_urlopen(monkeypatch, {GREENHOUSE_URL: ({"nope": 1}, JSON), LEVER_URL: ({"jobs": []}, JSON),
                                  ASHBY_URL: ([], JSON)})
    for kind, board in (("greenhouse", "examplegh"), ("lever", "examplelever"), ("ashby", "exampleashby")):
        with pytest.raises(ValidationError):
            feeds.load_feed(kind, board)


def test_http_error_and_non_json(monkeypatch):
    install_urlopen(monkeypatch, {GREENHOUSE_URL: 404, LEVER_URL: ("<html>oops</html>", "text/html")})
    with pytest.raises(ValidationError, match="HTTP 404"):
        feeds.load_feed("greenhouse", "examplegh")
    with pytest.raises(ValidationError, match="did not return JSON"):
        feeds.load_feed("lever", "examplelever")


@pytest.mark.parametrize(
    "amount, interval, expected",
    [(100, "per-hour-wage", 208000), (5000, "1 MONTH", 60000), (90000, "1 YEAR", 90000),
     (None, "1 YEAR", None), ("abc", "1 YEAR", None), (1000, None, 1000)],
)
def test_annualise(amount, interval, expected):
    assert feeds._annual(amount, interval) == expected
