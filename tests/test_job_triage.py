"""`job triage`: scam-check and fit-score open jobs in one run, ranked."""

from __future__ import annotations

from jobwise import db
from test_job_cli import add, seed_candidate


def test_triage_scores_unchecked_jobs_and_ranks_scams_last(initialised, cli):
    seed_candidate()
    good = add(cli, "frontend-senior-bengaluru.md")["id"]
    scam = add(cli, "scam-registration-fee-whatsapp.md")["id"]
    result = cli("job", "triage", "--json")
    assert result.code == 0, result.out + result.err
    jobs = result.json["data"]["jobs"]
    assert {row["job_id"] for row in jobs} == {good, scam}
    assert jobs[-1]["job_id"] == scam and jobs[-1]["verdict"].startswith("skip")
    saved = db.query("SELECT job_id, fit_band, scam_risk FROM assessments WHERE job_id = ? ORDER BY id DESC", (good,))
    assert saved[0]["fit_band"] is not None and saved[0]["scam_risk"] is not None


def test_triage_skips_checked_jobs_unless_all(initialised, cli):
    seed_candidate()
    add(cli, "backend-remote-usd.md")
    assert cli("job", "triage", "--json").json["data"]["checked"] == 1
    assert cli("job", "triage", "--json").json["data"]["checked"] == 0
    assert cli("job", "triage", "--all", "--json").json["data"]["checked"] == 1


def test_triage_dry_run_saves_nothing(initialised, cli):
    seed_candidate()
    add(cli, "backend-remote-usd.md")
    result = cli("job", "triage", "--dry-run", "--json")
    assert result.json["data"]["checked"] == 1
    assert db.query("SELECT COUNT(*) AS n FROM assessments")[0]["n"] == 0


def test_triage_limit_is_checked(initialised, cli):
    assert cli("job", "triage", "--limit", "0", "--json").code == 1
