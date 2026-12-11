"""`watch` group: watchlist of public boards."""

from __future__ import annotations

import json

import pytest

from job_fakes import GREENHOUSE_PAYLOAD, GREENHOUSE_URL, LEVER_URL, install_urlopen
from jobwise.jobs import watchlist
from jobwise.tracker import dates


def test_add_list_update_remove(initialised, cli):
    assert cli("watch", "add", "greenhouse", "examplecorp", "--filter", "frontend", "--json").json["data"]["created"]
    again = cli("watch", "add", "greenhouse", "EXAMPLECORP", "--filter", "react", "--json").json["data"]
    assert again["created"] is False
    listed = cli("watch", "list", "--json").json["data"]
    assert [b["filter"] for b in listed["boards"]] == ["react"] and listed["last_run"] is None
    assert cli("watch", "remove", "greenhouse", "examplecorp", "--json").json["data"]["removed"] is True
    assert cli("watch", "list", "--json").json["data"]["boards"] == []


@pytest.mark.parametrize("board", ["../etc", "a b", "", "x" * 101])
def test_bad_board_slug_is_rejected(initialised, cli, board):
    assert cli("watch", "add", "lever", board, "--json").code == 1


def test_run_saves_jobs_and_records_date(initialised, cli, monkeypatch):
    install_urlopen(monkeypatch, {GREENHOUSE_URL: (json.dumps(GREENHOUSE_PAYLOAD), "application/json")})
    watchlist.add({"kind": "greenhouse", "board": "examplegh"})
    result = cli("watch", "run", "--json")
    assert result.code == 0, result.out + result.err
    assert result.json["data"]["added"] >= 1
    assert watchlist.load()["last_run"] == dates.today().isoformat()


def test_run_keeps_going_when_a_board_fails(initialised, cli, monkeypatch):
    install_urlopen(monkeypatch, {LEVER_URL.replace('examplelever', 'missingco'): 404})
    watchlist.add({"kind": "lever", "board": "missingco"})
    result = cli("watch", "run", "--json")
    assert result.code == 0
    assert "error" in result.json["data"]["boards"][0]


def test_corrupt_watchlist_is_a_validation_error(initialised, cli):
    watchlist.watchlist_path().write_text("[]", encoding="utf-8")
    assert cli("watch", "list", "--json").code == 2


def test_failed_run_does_not_mark_the_day(initialised, cli, monkeypatch):
    install_urlopen(monkeypatch, {LEVER_URL.replace('examplelever', 'missingco'): 404})
    watchlist.add({"kind": "lever", "board": "missingco"})
    cli("watch", "run", "--json")
    assert watchlist.load()["last_run"] is None
