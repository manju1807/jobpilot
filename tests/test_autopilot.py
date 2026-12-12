"""Autopilot mode: config, criteria, batches, items and the upgrade of older workspaces."""

from __future__ import annotations

import json
import shutil

import pytest

from jobwise import db, paths
from jobwise.hooks import approval_prompt

CRITERIA = ("autopilot", "setup", "--role", "Backend Engineer", "--location", "Bengaluru",
            "--exclude-company", "Blocked Co", "--batch-size", "3")


def _job(company: str, url: str, *, band: float | None = 4.5, scam: str | None = "low") -> int:
    now = db.utc_now()
    job_id = db.insert("jobs", {"company": company, "title": "Backend Engineer", "url": url,
                                "first_seen": now, "last_seen": now})
    if band is not None or scam is not None:
        db.insert("assessments", {"job_id": job_id, "fit_band": band, "fit_score": 80 if band else None,
                                  "scam_risk": scam, "created_at": now})
    return job_id


def _resume(tmp_path, name: str = "resume.pdf", **extra) -> int:
    path = tmp_path / name
    path.write_bytes(b"%PDF-1.4 fictional")
    return db.insert("resumes", {"label": name, "kind": "original", "path": str(path),
                                 "created_at": db.utc_now(), **extra})


@pytest.fixture
def ready(initialised, cli, tmp_path):
    assert cli(*CRITERIA, "--json").code == 0
    assert cli("autopilot", "on", "--json").code == 0
    _resume(tmp_path)
    return initialised


def _typed(env, text: str) -> bool:
    """What the UserPromptSubmit hook does when the user types ``text``."""
    return approval_prompt.record(json.dumps({"prompt": text}), env.env)


def _approve(cli, env, batch_id: int):
    _typed(env, f"yes, apply batch {batch_id}")
    return cli("autopilot", "approve", str(batch_id), "--json")


def _session(env) -> dict:
    return json.loads((env.state / "autopilot-session.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------- run mode


def test_safe_mode_is_the_default_for_new_and_old_configs(initialised, cli):
    assert cli("config", "get", "run_mode", "--json").json["data"] == {"run_mode": "safe"}
    raw = paths.read_config_file()
    raw.pop("run_mode", None)
    raw.pop("autopilot", None)
    paths.save_config(raw)  # an older config written before Autopilot existed
    assert paths.load_config()["run_mode"] == "safe"
    assert cli("autopilot", "status", "--json").json["data"]["run_mode"] == "safe"


def test_autopilot_cannot_turn_on_without_finalised_criteria(initialised, cli):
    refused = cli("autopilot", "on", "--json")
    assert refused.code == 2 and "criteria" in refused.json["error"]
    via_config = cli("config", "set", "run_mode", "autopilot", "--json")
    assert via_config.code == 2 and "criteria" in via_config.json["error"]


def test_criteria_set_on_and_off(initialised, cli):
    saved = cli(*CRITERIA, "--json")
    assert saved.code == 0
    value = saved.json["data"]["autopilot"]
    assert value["roles"] == ["Backend Engineer"] and value["batch_size"] == 3 and value["finalized_at"]
    on = cli("autopilot", "on", "--json")
    assert on.code == 0 and on.json["data"]["extension"]["loaded"] is False
    assert paths.load_config()["run_mode"] == "autopilot"
    assert cli("autopilot", "off", "--json").json["data"]["run_mode"] == "safe"


@pytest.mark.parametrize("args, message", [
    (("--batch-size", "0"), "batch_size"),
    (("--batch-size", "99"), "batch_size"),
    (("--min-salary", "-5"), "min_salary"),
])
def test_criteria_validation(initialised, cli, args, message):
    result = cli("autopilot", "setup", "--role", "SRE", *args, "--json")
    assert result.code == 2 and message in result.json["error"]


def test_config_rejects_a_bad_autopilot_value(initialised, cli):
    result = cli("config", "set", "autopilot", '{"roles": [], "bogus": 1}', "--json")
    assert result.code == 2


# ----------------------------------------------------------------------- batches


def test_propose_applies_every_gate(ready, cli):
    good = _job("Acme", "https://careers.acme.example.com/jobs/1")
    board = _job("Board Co", "https://in.indeed.com/viewjob?jk=123")
    low = _job("Lowfit", "https://lowfit.example.com/jobs/2", band=2.0)
    scam = _job("Shady", "https://shady.example.com/jobs/3", scam="high")
    unscored = _job("Fresh", "https://fresh.example.com/jobs/4", band=None, scam=None)
    blocked = _job("Blocked Co", "https://blocked.example.com/jobs/5")
    result = cli("autopilot", "propose", "--jobs", f"{good},{board},{low},{scam},{unscored},{blocked}",
                 "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert [i["job_id"] for i in data["items"]] == [good]
    reasons = {e["job_id"]: e["reason"] for e in data["excluded"]}
    assert "job board" in reasons[board]
    assert "below your threshold" in reasons[low]
    assert "scam risk is high" in reasons[scam]
    assert "job triage" in reasons[unscored]
    assert "exclude list" in reasons[blocked]


def test_board_job_can_use_the_company_apply_url(ready, cli):
    job = _job("Board Co", "https://www.naukri.com/job-listings-123")
    result = cli("autopilot", "propose", "--jobs", str(job),
                 "--apply-url", f"{job}=https://boards.greenhouse.io/boardco/jobs/9", "--json")
    assert result.code == 0, result.out
    assert result.json["data"]["items"][0]["apply_host"] == "boards.greenhouse.io"


def test_propose_respects_batch_size_and_daily_cap(ready, cli):
    jobs = [_job(f"Co{i}", f"https://co{i}.example.com/jobs/{i}") for i in range(5)]
    cli("config", "set", "daily_caps.ats", "2")
    cli("config", "set", "autopilot_caps.ats", "2")
    data = cli("autopilot", "propose", "--jobs", ",".join(map(str, jobs)), "--json").json["data"]
    assert len(data["items"]) == 2
    assert all("ats cap" in e["reason"] for e in data["excluded"])


def test_autopilot_raises_caps_but_keeps_higher_ones(ready, cli):
    from jobwise.commands import caps

    assert caps.status("naukri", autopilot=True)["cap"] == 25
    assert cli("caps", "check", "naukri", "--json").json["data"]["cap"] == 10, "manual applies keep daily_caps"
    cli("config", "set", "daily_caps.naukri", "60")
    assert caps.status("naukri", autopilot=True)["cap"] == 60
    cli("autopilot", "off")
    assert caps.status("linkedin", autopilot=True)["cap"] == 5


def test_boards_need_the_users_opt_in(ready, cli):
    linked = _job("Linked Co", "https://www.linkedin.com/jobs/view/3912345678/")
    data = cli("autopilot", "propose", "--jobs", str(linked), "--json").json
    assert data["ok"] is False and "not in your Autopilot boards" in str(data)


def test_status_says_when_autopilot_skips_linkedin_and_naukri(ready, cli):
    status = cli("autopilot", "status", "--json").json["data"]
    assert status["boards"] == [] and "company portals only" in status["boards_hint"]
    assert "'autopilot boards --add linkedin --add naukri'" in status["boards_hint"]
    assert cli("autopilot", "boards", "--add", "naukri", "--json").code == 0
    status = cli("autopilot", "status", "--json").json["data"]
    assert status["boards"] == ["naukri"] and "linkedin" in status["boards_hint"]


def test_boards_add_and_remove_keep_the_other_criteria(ready, cli):
    before = paths.load_config()["autopilot"]
    added = cli("autopilot", "boards", "--add", "naukri", "--add", "linkedin", "--add", "naukri", "--json")
    assert added.code == 0 and added.json["data"]["boards"] == ["naukri", "linkedin"]
    after = paths.load_config()["autopilot"]
    assert after["boards"] == ["naukri", "linkedin"]
    assert {k: v for k, v in after.items() if k != "boards"} == {k: v for k, v in before.items() if k != "boards"}
    removed = cli("autopilot", "boards", "--remove", "linkedin", "--json")
    assert removed.json["data"]["boards"] == ["naukri"]
    assert cli("autopilot", "boards", "--json").json["data"]["boards"] == ["naukri"]


def test_boards_need_finalised_criteria_and_a_known_board(initialised, cli):
    refused = cli("autopilot", "boards", "--add", "naukri", "--json")
    assert refused.code == 2 and "criteria" in refused.json["error"]
    assert cli(*CRITERIA, "--json").code == 0
    unknown = cli("autopilot", "boards", "--add", "indeed", "--json")
    assert unknown.code != 0 and "invalid choice" in unknown.json["error"]
    assert paths.load_config()["autopilot"]["boards"] == []


def test_linkedin_and_naukri_jobs_join_a_batch(ready, cli, jp_env):
    assert cli(*CRITERIA, "--board", "linkedin", "--board", "naukri", "--json").code == 0
    linked = _job("Linked Co", "https://linkedin.com/jobs/view/3912345678/")
    nauk = _job("Nauk Co", "https://www.naukri.com/job-listings-data-analyst-nauk-co-bengaluru-3-to-5-years-120125001234")
    search = _job("Search Co", "https://www.linkedin.com/in/someone?next=/jobs/view/3912345678")
    data = cli("autopilot", "propose", "--jobs", f"{linked},{nauk},{search}", "--json").json["data"]
    assert [i["job_id"] for i in data["items"]] == [linked, nauk]
    assert "not one linkedin job" in data["excluded"][0]["reason"]
    _approve(cli, jp_env, data["batch"]["id"])
    item = data["items"][0]["id"]
    assert cli("autopilot", "start", str(item), "--portal-url", "https://boards.greenhouse.io/x/jobs/1",
               "--json").code == 2
    started = cli("autopilot", "start", str(item), "--json").json["data"]
    assert started["allowed_hosts"] == ["www.linkedin.com"]
    assert _session(jp_env)["current"]["board_job"] == {"board": "linkedin", "id": "3912345678"}
    done = cli("autopilot", "done", str(item), "--result", "submitted", "--json").json["data"]
    assert done["caps"]["board"] == "linkedin" and done["caps"]["used"] == 1
    app = db.query("SELECT channel FROM applications WHERE job_id = ?", (linked,))
    assert app[0]["channel"] == "linkedin"


def test_approve_needs_autopilot_on(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    batch = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    cli("autopilot", "off")
    refused = _approve(cli, jp_env, batch)
    assert refused.code == 2 and "Autopilot is off" in refused.json["error"]
    assert not (jp_env.state / "autopilot-session.json").exists()


def test_full_batch_records_the_tracker_and_releases_the_guard(ready, cli, jp_env):
    first = _job("Acme", "https://careers.acme.example.com/jobs/1")
    second = _job("Globex", "https://jobs.lever.co/globex/2")
    proposed = cli("autopilot", "propose", "--jobs", f"{first},{second}", "--json").json["data"]
    batch_id = proposed["batch"]["id"]
    approved = _approve(cli, jp_env, batch_id)
    assert approved.code == 0 and approved.json["data"]["batch"]["status"] == "approved"
    assert _session(jp_env)["current"] is None
    assert (jp_env.state / "apply-session.json").exists()

    items = [i["id"] for i in proposed["items"]]
    started = cli("autopilot", "start", str(items[0]), "--json").json["data"]
    assert started["allowed_hosts"][0] == "careers.acme.example.com"
    assert not any("greenhouse" in host for host in started["allowed_hosts"])
    assert _session(jp_env)["current"]["resume_sha256"]
    assert _session(jp_env)["current"]["item_id"] == items[0]
    busy = cli("autopilot", "start", str(items[1]), "--json")
    assert busy.code == 2 and "still in progress" in busy.json["error"]

    done = cli("autopilot", "done", str(items[0]), "--result", "submitted", "--json").json["data"]
    assert done["caps"]["used"] == 1 and done["queued_left"] == 1
    assert _session(jp_env)["current"] is None

    cli("autopilot", "start", str(items[1]))
    lever = cli("autopilot", "status", "--json").json["data"]["batch"]["items"][1]
    assert lever["status"] == "in_progress"
    parked = cli("autopilot", "done", str(items[1]), "--result", "parked",
                 "--reason", "CAPTCHA on the form", "--json").json["data"]
    assert parked["queued_left"] == 0

    apps = {a["job_id"]: a for a in db.query("SELECT * FROM applications")}
    assert apps[first]["status"] == "applied" and apps[first]["channel"] == "company_site"
    assert apps[second]["status"] == "to_apply" and "CAPTCHA" in apps[second]["notes"]
    assert apps[second]["channel"] == "ats"
    assert db.get("autopilot_batches", batch_id)["status"] == "done"
    assert not (jp_env.state / "autopilot-session.json").exists()
    assert not (jp_env.state / "apply-session.json").exists()


def test_park_needs_a_reason(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    data = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]
    _approve(cli, jp_env, data["batch"]["id"])
    item = data["items"][0]["id"]
    cli("autopilot", "start", str(item))
    result = cli("autopilot", "done", str(item), "--result", "parked", "--json")
    assert result.code == 2 and "--reason" in result.json["error"]


def test_off_ends_a_running_batch(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    data = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]
    _approve(cli, jp_env, data["batch"]["id"])
    off = cli("autopilot", "off", "--json").json["data"]
    assert off["ended_batch"] == data["batch"]["id"]
    assert db.get("autopilot_items", data["items"][0]["id"])["status"] == "skipped"
    assert not (jp_env.state / "autopilot-session.json").exists()


def test_new_proposal_replaces_an_unapproved_one(ready, cli):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    first = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    second = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    assert db.get("autopilot_batches", first)["status"] == "cancelled" and second != first


def test_fixed_resume_mode_uses_the_fixed_resume(ready, cli, tmp_path):
    fixed = _resume(tmp_path, "fixed.pdf")
    cli("resume", "use", str(fixed))
    job = _job("Acme", "https://acme.example.com/jobs/1")
    item = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["items"][0]
    assert item["resume_id"] == fixed


# ----------------------------------------------------------------- upgrade path


def test_existing_v1_workspace_upgrades_without_losing_data(jp_env, tmp_path, monkeypatch):
    only_v1 = tmp_path / "v1-migrations"
    only_v1.mkdir()
    shutil.copy(db.MIGRATIONS_DIR / "001_init.sql", only_v1)
    real = db.MIGRATIONS_DIR
    monkeypatch.setattr(db, "MIGRATIONS_DIR", only_v1)
    conn = db.connect(create=True)
    now = db.utc_now()
    job = db.insert("jobs", {"company": "Old Co", "title": "Dev", "first_seen": now, "last_seen": now}, conn=conn)
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "MIGRATIONS_DIR", real)
    conn = db.connect()
    try:
        assert db.schema_version(conn) == db.latest_version() >= 2
        assert {"autopilot_batches", "autopilot_items"} <= set(db.table_names(conn))
        assert db.get("jobs", job, conn=conn)["company"] == "Old Co"
    finally:
        conn.close()


# ----------------------------------------------------------------- typed approval


def test_approve_needs_the_users_typed_phrase(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    batch = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    untyped = cli("autopilot", "approve", str(batch), "--json")
    assert untyped.code == 2 and f"yes, apply batch {batch}" in untyped.json["error"]
    _typed(jp_env, f"yes, apply batch {batch + 1}")
    wrong = cli("autopilot", "approve", str(batch), "--json")
    assert wrong.code == 2
    assert _approve(cli, jp_env, batch).code == 0


def test_typed_approval_is_single_use(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    batch = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    _typed(jp_env, f"Yes apply batch {batch}")
    assert cli("autopilot", "approve", str(batch), "--json").code == 0
    assert not (jp_env.state / "autopilot-approval.json").exists()


@pytest.mark.parametrize("text, expected", [
    ("yes, apply batch 3", 3), ("YES apply batch #12 please", 12), ("ok go", None),
    ("yes, apply batch 3 and yes, apply batch 4", None), ("eyes, apply batch 3", None),
])
def test_approval_phrase(text, expected):
    assert approval_prompt.approved_batch(text) == expected


def test_config_safe_mode_ends_the_batch(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    batch = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    _approve(cli, jp_env, batch)
    assert cli("config", "set", "run_mode", "safe", "--json").code == 0
    assert db.get("autopilot_batches", batch)["status"] == "done"
    assert not (jp_env.state / "autopilot-session.json").exists()


def test_users_own_apply_session_survives_a_batch(ready, cli, jp_env):
    assert cli("browser", "session", "start", "--minutes", "480").code == 0
    job = _job("Acme", "https://acme.example.com/jobs/1")
    batch = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]["batch"]["id"]
    _approve(cli, jp_env, batch)
    cli("autopilot", "end")
    assert (jp_env.state / "apply-session.json").exists()


def test_submitted_is_recorded_even_when_already_tracked(ready, cli, jp_env):
    job = _job("Acme", "https://acme.example.com/jobs/1")
    data = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]
    _approve(cli, jp_env, data["batch"]["id"])
    item = data["items"][0]["id"]
    cli("autopilot", "start", str(item))
    cli("app", "add", "--job", str(job), "--status", "to_apply", "--channel", "company_site")
    cli("config", "set", "fit_threshold", "5")
    done = cli("autopilot", "done", str(item), "--result", "submitted", "--json")
    assert done.code == 0, done.out
    app = db.query("SELECT * FROM applications WHERE job_id = ?", (job,))
    assert len(app) == 1 and app[0]["status"] == "applied"


def test_portal_url_must_be_an_ats(ready, cli, jp_env):
    job = _job("Acme", "https://careers.acme.example.com/jobs/1")
    data = cli("autopilot", "propose", "--jobs", str(job), "--json").json["data"]
    _approve(cli, jp_env, data["batch"]["id"])
    item = str(data["items"][0]["id"])
    board = cli("autopilot", "start", item, "--portal-url", "https://www.linkedin.com/jobs/1", "--json")
    assert board.code == 2
    ok = cli("autopilot", "start", item, "--portal-url", "https://boards.greenhouse.io/acme/jobs/1", "--json")
    assert ok.code == 0 and "boards.greenhouse.io" in ok.json["data"]["allowed_hosts"]
    assert "greenhouse.io" not in ok.json["data"]["allowed_hosts"]
