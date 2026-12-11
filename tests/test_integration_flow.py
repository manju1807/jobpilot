"""Package R: cross-package end-to-end run of the CLI on fictional fixtures.

Every step runs `scripts/jobpilot.py` in a fresh interpreter (``cli_subprocess``), so the
test exercises the real entry point, command discovery and the database on disk:

init -> profile import-resume -> resume score -> job add --text -> job assess -> job scam
-> app add -> app list --due -> app export -> app import (idempotent) -> report weekly
-> export -> delete-all --yes.

The tracker round-trip runs as xlsx (skipped without openpyxl) and as csv.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from conftest import REPO_ROOT

pytestmark = pytest.mark.integration

FIXTURES = REPO_ROOT / "skill-evals" / "fixtures"
RESUME = FIXTURES / "resumes" / "jobfit-frontend-candidate.md"
JD_GOOD = FIXTURES / "jds" / "frontend-senior-bengaluru.md"
JD_SCAM = FIXTURES / "jds" / "scam-registration-fee-whatsapp.md"
HAS_OPENPYXL = importlib.util.find_spec("openpyxl") is not None
DAYS_AGO_APPLIED = 14
EXIT_OK = 0
EXIT_NOT_INITIALISED = 4


def _ok(result, step: str) -> dict:
    """Assert a --json call succeeded and return its data payload."""
    assert result.code == EXIT_OK, f"{step}: exit {result.code}\n{result.out}\n{result.err}"
    envelope = result.json
    assert envelope["ok"] is True and envelope["error"] is None, f"{step}: {envelope}"
    return envelope["data"]


def _tracker_args(fmt: str, folder: Path) -> list[str]:
    return [f"--{fmt}", str(folder / f"tracker.{fmt}")]


@pytest.mark.parametrize(
    "fmt",
    [
        pytest.param("xlsx", marks=pytest.mark.skipif(not HAS_OPENPYXL, reason="openpyxl not installed")),
        "csv",
    ],
)
def test_end_to_end_flow(jp_env, cli_subprocess, fmt):
    run = cli_subprocess

    init = _ok(run("init", "--json"), "init")
    assert Path(init["db"]).is_file()

    imported = _ok(run("profile", "import-resume", str(RESUME), "--json"), "profile import-resume")
    resume_id = imported["resume"]["id"]
    assert imported["resume"]["kind"] == "original"
    assert imported["facts_found"] > 0
    assert Path(imported["resume"]["path"]).is_file()

    score = _ok(run("resume", "score", str(resume_id), "--json"), "resume score")
    assert 0 <= score["total"] <= 100

    job = _ok(run("job", "add", "--text", str(JD_GOOD), "--json"), "job add")
    job_id = job["id"]
    assert job["created"] is True and job["title"]

    fit = _ok(run("job", "assess", str(job_id), "--json"), "job assess")
    assert 0 <= fit["fit_score"] <= 100
    assert 1 <= fit["fit_band"] <= 5
    assert 0 <= fit["confidence"] <= 1

    scam_job = _ok(run("job", "add", "--text", str(JD_SCAM), "--json"), "job add (scam)")
    scam = _ok(run("job", "scam", str(scam_job["id"]), "--json"), "job scam")
    assert scam["risk"] == "high"
    clean = _ok(run("job", "scam", str(job_id), "--json"), "job scam (clean)")
    assert clean["risk"] == "low"

    applied_on = (date.today() - timedelta(days=DAYS_AGO_APPLIED)).isoformat()
    added = _ok(
        run("app", "add", "--job", str(job_id), "--channel", "naukri", "--date", applied_on, "--json"),
        "app add",
    )
    app_id = added["application"]["id"]
    assert added["application"]["status"] == "applied"

    due = _ok(run("app", "list", "--due", "--json"), "app list --due")
    assert [row["id"] for row in due] == [app_id]

    out_dir = jp_env.root / "tracker"
    out_dir.mkdir()
    exported = _ok(run("app", "export", *_tracker_args(fmt, out_dir), "--json"), "app export")
    assert exported["rows"] == 1 and Path(exported["path"]).is_file()

    for attempt in (1, 2):
        imported_back = _ok(run("app", "import", *_tracker_args(fmt, out_dir), "--json"), f"app import #{attempt}")
        assert imported_back["created"] == 0, imported_back
        assert imported_back["updated"] == 0, imported_back
        assert imported_back["unchanged"] == 1, imported_back
    every_app = _ok(run("app", "list", "--json"), "app list")
    assert [row["id"] for row in every_app] == [app_id]

    weekly = _ok(run("report", "weekly", "--json"), "report weekly")
    assert Path(weekly["path"]).is_file()

    export_dir = jp_env.root / "export"
    exported_all = _ok(run("export", "--out", str(export_dir), "--json"), "export")
    assert exported_all["tables"]["applications"] == 1
    assert exported_all["tables"]["jobs"] == 2
    assert any(export_dir.rglob("*.json"))

    deleted = _ok(run("delete-all", "--yes", "--json"), "delete-all")
    assert deleted["deleted"]
    assert not (jp_env.workspace / "jobpilot.db").exists()
    after = run("app", "list", "--json")
    assert after.code == EXIT_NOT_INITIALISED, after.out + after.err
    assert json.loads(after.out)["ok"] is False
    # The export written outside the workspace survives delete-all.
    assert any(export_dir.rglob("*.json"))


def test_delete_all_requires_yes(jp_env, cli_subprocess):
    _ok(cli_subprocess("init", "--json"), "init")
    refused = cli_subprocess("delete-all", "--json")
    assert refused.code != EXIT_OK
    assert (jp_env.workspace / "jobpilot.db").is_file()
