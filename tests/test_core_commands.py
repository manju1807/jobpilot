"""`config`, `audit` and `envelope` command groups."""

from __future__ import annotations

import json

import pytest

from jobpilot import paths, schema

ENVELOPE = {
    "agent": "job-fit-analyst",
    "status": "partial",
    "findings": ["React matches; GraphQL missing"],
    "evidence": [{"claim": "React in bullets", "source": "db:resumes/1"}],
    "confidence": 0.7,
    "risks": ["salary not stated"],
    "recommendation": "Shortlist",
    "next_action": "Ask the user",
    "proposed_writes": [{"command": "app add --job 12 --channel naukri", "reason": "fit 4.1"}],
}


# --------------------------------------------------------------------------- config


def test_config_get_all_and_key(initialised, cli):
    everything = cli("config", "get", "--json").json["data"]
    assert everything["apply_mode"] == "plan" and everything["fit_threshold"] == 4.0
    assert cli("config", "get", "region", "--json").json["data"] == {"region": "global"}
    assert cli("config", "get", "daily_caps.linkedin", "--json").json["data"] == {"daily_caps.linkedin": 5}
    assert cli("config", "get", "region").out.strip() == "global"
    assert cli("config", "get", "fit_threshold").out.strip() == "4.0"


@pytest.mark.parametrize("key", ["nope", "daily_caps.nope", "region.sub"])
def test_config_get_unknown_key(initialised, cli, key):
    assert cli("config", "get", key).code == 2


@pytest.mark.parametrize(
    "key, raw, expected",
    [
        ("region", "india", "india"),
        ("currency", "INR", "INR"),
        ("fit_threshold", "3.5", 3.5),
        ("fit_threshold", "5", 5),
        ("apply_mode", "assist", "assist"),
        ("browser_backend", "chrome", "chrome"),
        ("daily_caps", '{"naukri": 3}', {"naukri": 3}),
        ("extension_path", "null", None),
    ],
)
def test_config_set_valid(initialised, cli, key, raw, expected):
    result = cli("config", "set", key, raw, "--json")
    assert result.code == 0, result.out
    assert result.json["data"] == {key: expected}
    assert paths.load_config()[key] == expected


def test_config_set_dotted_cap(initialised, cli):
    assert cli("config", "set", "daily_caps.naukri", "8").code == 0
    assert paths.load_config()["daily_caps"] == {"naukri": 8, "linkedin": 5, "ats": 15}


def test_config_set_path_is_expanded(initialised, cli):
    cli("config", "set", "extension_path", "~/my-ext")
    assert paths.load_config()["extension_path"] == str((initialised.home / "my-ext").resolve())


@pytest.mark.parametrize(
    "key, raw",
    [
        ("apply_mode", "auto"),
        ("browser_backend", "firefox"),
        ("fit_threshold", "9"),
        ("fit_threshold", "high"),
        ("fit_threshold", "true"),
        ("currency", "rupees"),
        ("region", "India!"),
        ("daily_caps", "[]"),
        ("daily_caps.naukri", "-1"),
        ("daily_caps.naukri", "2.5"),
        ("schema_version", "9"),
        ("region.sub", "x"),
        ("unknown_key", "1"),
        ("workspace", '""'),
    ],
)
def test_config_set_invalid(initialised, cli, key, raw):
    before = paths.read_config_file()
    result = cli("config", "set", key, raw, "--json")
    assert result.code == 2, result.out
    assert result.json["ok"] is False
    assert paths.read_config_file() == before


def test_config_set_is_audited(initialised, cli):
    cli("config", "set", "region", "india")
    event = cli("audit", "list", "--limit", "1", "--json").json["data"][0]
    assert event["action"] == "config.set" and event["target"] == "region"
    assert event["details"] == {"old": "global", "new": "india"}


def test_config_set_before_init_does_not_create_db(jp_env, cli):
    assert cli("config", "set", "region", "india").code == 0
    assert paths.read_config_file() == {"region": "india"}
    assert not (jp_env.workspace / "jobpilot.db").exists()


# ---------------------------------------------------------------------------- audit


def test_audit_log_and_list(initialised, cli):
    result = cli("audit", "log", "--action", "app.submit", "--target", "applications/3",
                 "--approval", "user", "--actor", "skill:naukri-apply", "--details", '{"board": "naukri"}', "--json")
    assert result.code == 0
    event_id = result.json["data"]["id"]
    events = cli("audit", "list", "--json").json["data"]
    assert events[0]["id"] == event_id
    assert events[0]["actor"] == "skill:naukri-apply"
    assert events[0]["details"] == {"board": "naukri", "claimed": True}
    assert events[0]["approval"] == "none", "a skill cannot record a user approval"
    assert "app.submit" in cli("audit", "list").out


def test_audit_jsonl_matches_schema(initialised, cli):
    cli("audit", "log", "--action", "a", "--target", "t")
    lines = (initialised.workspace / "audit" / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        assert schema.validate_named(json.loads(line), "audit-event") == []


def test_audit_list_limit(initialised, cli):
    for index in range(3):
        cli("audit", "log", "--action", f"a{index}", "--target", "t")
    events = cli("audit", "list", "--limit", "2", "--json").json["data"]
    assert [e["action"] for e in events] == ["a2", "a1"]
    assert cli("audit", "list", "--limit", "0").code == 2


@pytest.mark.parametrize(
    "extra, code",
    [
        (["--details", "{bad"], 2),
        (["--details", "[1]"], 2),
        (["--actor", "robot"], 2),
        (["--approval", "maybe"], 1),
    ],
)
def test_audit_log_rejects_bad_input(initialised, cli, extra, code):
    assert cli("audit", "log", "--action", "a", "--target", "t", *extra).code == code


def test_audit_log_requires_action_and_target(initialised, cli):
    assert cli("audit", "log", "--action", "a").code == 1


def test_audit_requires_init(jp_env, cli):
    assert cli("audit", "list").code == 4
    assert cli("audit", "log", "--action", "a", "--target", "t").code == 4


def test_empty_audit_list_text(jp_env, cli):
    from jobpilot import db

    db.connect(create=True).close()
    assert cli("audit", "list").out.strip() == "No audit events yet."


# ------------------------------------------------------------------------- envelope


def test_envelope_valid_json_file(jp_env, cli, tmp_path):
    path = tmp_path / "env.json"
    path.write_text(json.dumps(ENVELOPE), encoding="utf-8")
    result = cli("envelope", "validate", str(path), "--json")
    assert result.code == 0
    assert result.json["data"] == {"valid": True, "agent": "job-fit-analyst", "status": "partial",
                                   "proposed_writes": 1}


def test_envelope_from_markdown_message(jp_env, cli, tmp_path):
    message = "Here is my analysis.\n\n```json\n" + json.dumps(ENVELOPE, indent=2) + "\n```\n"
    path = tmp_path / "message.md"
    path.write_text(message, encoding="utf-8")
    assert cli("envelope", "validate", str(path)).code == 0


def test_envelope_from_stdin(jp_env, cli):
    assert cli("envelope", "validate", "-", stdin=json.dumps(ENVELOPE)).code == 0


def test_envelope_from_stdin_subprocess(cli_subprocess):
    result = cli_subprocess("envelope", "validate", "-", "--json", stdin=json.dumps(ENVELOPE))
    assert result.code == 0 and json.loads(result.out)["data"]["valid"] is True


@pytest.mark.parametrize(
    "payload",
    [
        {**ENVELOPE, "confidence": 2},
        {**ENVELOPE, "status": "done"},
        {**ENVELOPE, "extra": 1},
        {k: v for k, v in ENVELOPE.items() if k != "agent"},
        {**ENVELOPE, "proposed_writes": [{"command": "app add --job 1; rm -rf ~", "reason": "x"}]},
        {**ENVELOPE, "proposed_writes": [{"command": "app add $(whoami)", "reason": "x"}]},
        [ENVELOPE],
    ],
)
def test_envelope_invalid(jp_env, cli, payload):
    result = cli("envelope", "validate", "-", "--json", stdin=json.dumps(payload))
    assert result.code == 2
    assert result.json["ok"] is False and result.json["data"]["errors"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no json here",
        "```json\n{}\n```\n```json\n{}\n```",
        "```json\n{not json}\n```",
    ],
)
def test_envelope_unparseable(jp_env, cli, text):
    assert cli("envelope", "validate", "-", stdin=text).code == 2


def test_envelope_missing_file(jp_env, cli, tmp_path):
    assert cli("envelope", "validate", str(tmp_path / "nope.json")).code == 1
