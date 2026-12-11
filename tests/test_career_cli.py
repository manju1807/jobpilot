"""`interview` and `offer` CLI verbs (package F2). Fictional data only."""

from __future__ import annotations

import json

import pytest

from jobpilot import audit, db


@pytest.fixture
def application(initialised):
    """One fictional job and application, inserted through the foundation db helpers."""
    now = db.utc_now()
    job_id = db.insert("jobs", {"company": "Example Labs", "title": "Backend Engineer",
                                "status": "applied", "first_seen": now, "last_seen": now})
    return db.insert("applications", {"job_id": job_id, "channel": "naukri", "status": "interview"})


def _actions():
    return [event["action"] for event in audit.list_events(100)]


# --------------------------------------------------------------------------- interview


def test_interview_add_and_list(application, cli):
    result = cli("interview", "add", "--application", application, "--stage", "technical 1",
                 "--scheduled-at", "2099-03-02T10:00+05:30", "--json")
    assert result.code == 0, result.out + result.err
    data = result.json["data"]
    assert data["scheduled_at"] == "2099-03-02T04:30:00Z"
    assert data["questions"] == []
    assert "interview.add" in _actions()

    listed = cli("interview", "list", "--json").json["data"]
    assert listed[0]["company"] == "Example Labs" and listed[0]["stage"] == "technical 1"


def test_interview_list_upcoming_filters_and_orders(application, cli):
    for stage, when in [("onsite", "2099-05-01T09:00Z"), ("screen", "2001-01-01T09:00Z"),
                        ("hr", "2099-04-01T09:00Z")]:
        assert cli("interview", "add", "--application", application, "--stage", stage,
                   "--scheduled-at", when).code == 0
    upcoming = cli("interview", "list", "--upcoming", "--json").json["data"]
    assert [row["stage"] for row in upcoming] == ["hr", "onsite"]
    everything = cli("interview", "list", "--json").json["data"]
    assert [row["stage"] for row in everything] == ["screen", "hr", "onsite"]
    human = cli("interview", "list", "--upcoming")
    assert "Example Labs" in human.out


def test_interview_list_empty_message(initialised, cli):
    assert "No upcoming interviews" in cli("interview", "list", "--upcoming").out


@pytest.mark.parametrize("when", ["2099-03-02", "next tuesday", ""])
def test_interview_add_rejects_bad_time(application, cli, when):
    assert cli("interview", "add", "--application", application, "--stage", "x",
               "--scheduled-at", when).code == 2


def test_interview_add_unknown_application(initialised, cli):
    result = cli("interview", "add", "--application", 999, "--stage", "x",
                 "--scheduled-at", "2099-01-01T10:00Z", "--json")
    assert result.code == 2 and "does not exist" in result.json["error"]


def test_interview_note_appends_questions_and_sets_fields(application, cli):
    cli("interview", "add", "--application", application, "--stage", "technical 1",
        "--scheduled-at", "2099-01-01T10:00Z")
    first = cli("interview", "note", "1", "--questions", '["Design a rate limiter"]', "--json")
    assert first.code == 0, first.out
    second = cli("interview", "note", "1", "--questions", "-", "--notes", "went well",
                 "--feedback", "strong on APIs", "--outcome", "passed", "--json",
                 stdin=json.dumps([{"q": "Explain DB indexes", "answered": "partly"}]))
    data = second.json["data"]
    assert data["questions"] == ["Design a rate limiter", {"q": "Explain DB indexes", "answered": "partly"}]
    assert data["notes"] == "went well" and data["outcome"] == "passed"
    assert _actions().count("interview.note") == 2


@pytest.mark.parametrize(
    "extra",
    [[], ["--questions", "not json"], ["--questions", '{"q": 1}'], ["--questions", '[""]'],
     ["--outcome", "maybe"]],
)
def test_interview_note_validation(application, cli, extra):
    cli("interview", "add", "--application", application, "--stage", "x",
        "--scheduled-at", "2099-01-01T10:00Z")
    assert cli("interview", "note", "1", *extra).code in (1, 2)


def test_interview_note_unknown_id(initialised, cli):
    assert cli("interview", "note", "42", "--notes", "x").code == 2


def test_interview_needs_init(jp_env, cli):
    assert cli("interview", "list").code == 4


# --------------------------------------------------------------------------- offer


def test_offer_add_with_company(initialised, cli):
    result = cli("offer", "add", "--company", "Sample Systems", "--fixed", "2000000",
                 "--variable", "200000", "--currency", "inr", "--esops-text", "1,000 units over 4 years",
                 "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["currency"] == "INR" and data["fixed"] == 2_000_000
    assert "offer.add" in _actions()


def test_offer_add_takes_company_from_application(application, cli):
    data = cli("offer", "add", "--application", application, "--fixed", "1800000", "--json").json["data"]
    assert data["company"] == "Example Labs" and data["application_id"] == application
    assert data["currency"] == "USD"  # config default


@pytest.mark.parametrize(
    "args",
    [
        ["--fixed", "100"],                                       # no company or application
        ["--company", "X", "--fixed", "0"],
        ["--company", "X", "--fixed", "100", "--variable", "-1"],
        ["--company", "X", "--fixed", "100", "--currency", "rupees"],
        ["--application", "77", "--fixed", "100"],
        ["--application", "77", "--company", "X", "--fixed", "100"],
        ["--company", "X", "--fixed", "nan"],
        ["--company", "X", "--fixed", "100", "--variable", "inf"],
    ],
)
def test_offer_add_validation(initialised, cli, args):
    assert cli("offer", "add", *args).code == 2


def _seed_offers(cli):
    cli("offer", "add", "--company", "Example Labs", "--fixed", "1800000", "--variable", "200000",
        "--currency", "INR")                                       # first year 20,00,000
    cli("offer", "add", "--company", "Sample Systems", "--fixed", "2000000", "--joining-bonus",
        "100000", "--currency", "INR")                             # first year 21,00,000
    cli("offer", "add", "--company", "Demo Works", "--fixed", "1600000", "--variable", "400000",
        "--currency", "INR")                                       # first year 20,00,000, lower fixed


def test_offer_compare_ordering_and_label(initialised, cli):
    _seed_offers(cli)
    report = cli("offer", "compare", "--json").json["data"]
    assert [row["company"] for row in report["offers"]] == ["Sample Systems", "Example Labs", "Demo Works"]
    assert report["label"] == "estimate, not tax advice"
    assert report["region"] == "global"
    assert "in_hand" not in report["offers"][0]


def test_offer_compare_india_in_hand(initialised, cli):
    _seed_offers(cli)
    result = cli("offer", "compare", "--region", "india", "--basic-pct", "0.4", "--state", "delhi", "--json")
    assert result.code == 0, result.out
    top = result.json["data"]["offers"][0]
    # Sample Systems: fixed 20,00,000, basic 40% -> PF 96,000; Delhi -> PT 0.
    # Tax: taxable 19,25,000 -> 1,20,000 + 20% of 3,25,000 = 1,85,000; cess 7,400 -> 1,92,400.
    # In-hand = 20,00,000 - 96,000 - 0 - 1,92,400 = 17,11,600.
    assert top["in_hand"]["annual_in_hand"] == 1_711_600
    assert top["in_hand"]["label"] == "estimate, not tax advice"
    human = cli("offer", "compare", "--region", "india")
    assert "estimate, not tax advice" in human.out and "in-hand" in human.out


def test_offer_compare_uses_config_region(initialised, cli):
    _seed_offers(cli)
    cli("config", "set", "region", "india")
    report = cli("offer", "compare", "--json").json["data"]
    assert report["region"] == "india" and report["offers"][0]["in_hand"]


def test_offer_compare_ids_filter(initialised, cli):
    _seed_offers(cli)
    report = cli("offer", "compare", "--ids", "3,1", "--json").json["data"]
    assert sorted(row["id"] for row in report["offers"]) == [1, 3]
    assert cli("offer", "compare", "--ids", "9").code == 2
    assert cli("offer", "compare", "--ids", "a").code == 2


@pytest.mark.parametrize("args", [["--basic-pct", "2"], ["--state", "atlantis"]])
def test_offer_compare_india_parameter_validation(initialised, cli, args):
    _seed_offers(cli)
    assert cli("offer", "compare", "--region", "india", *args).code == 2


def test_offer_compare_empty(initialised, cli):
    assert "No offers recorded yet" in cli("offer", "compare").out


def test_offer_add_defaults_to_inr_for_india_region(initialised, cli):
    cli("config", "set", "region", "india")
    data = cli("offer", "add", "--company", "Example Labs", "--fixed", "1500000", "--json").json["data"]
    assert data["currency"] == "INR"


def test_offer_compare_dedupes_ids(initialised, cli):
    _seed_offers(cli)
    report = cli("offer", "compare", "--ids", "1,1,2", "--json").json["data"]
    assert sorted(row["id"] for row in report["offers"]) == [1, 2]
