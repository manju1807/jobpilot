"""Shared file helpers: atomic writes (fsutil), text arguments (io_utils), UTF-8 streams, caps lock."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time

import pytest

from conftest import ENTRY
from jobpilot import cli as cli_module
from jobpilot import fsutil, io_utils
from jobpilot.commands import caps
from jobpilot.output import UsageError, ValidationError

# ----------------------------------------------------------------------- fsutil


def test_write_atomic_retries_a_transient_permission_error(tmp_path, monkeypatch):
    target = tmp_path / "out.json"
    real_replace = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError(13, "busy", str(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(fsutil.os, "replace", flaky)
    fsutil.write_json_atomic(target, {"a": 1})
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 1}
    assert calls["n"] == 2 and not list(tmp_path.glob(".~*"))


def test_write_atomic_gives_up_and_cleans_temp(tmp_path, monkeypatch):
    def locked(src, dst):
        raise PermissionError(13, "locked", str(dst))

    monkeypatch.setattr(fsutil.os, "replace", locked)
    monkeypatch.setattr(fsutil, "REPLACE_DELAY_SECONDS", 0)
    with pytest.raises(PermissionError):
        fsutil.write_text_atomic(tmp_path / "x.md", "hello")
    assert not list(tmp_path.iterdir())


# --------------------------------------------------------------------- io_utils


def test_read_text_arg_missing_file_is_usage_error(tmp_path):
    with pytest.raises(UsageError) as caught:
        io_utils.read_text_arg(str(tmp_path / "nope.txt"), "message")
    assert caught.value.exit_code == 1 and "message file not found" in caught.value.message


def test_read_text_arg_non_utf8_is_validation_error(tmp_path):
    path = tmp_path / "latin.txt"
    path.write_bytes("caf\xe9".encode("latin-1"))
    with pytest.raises(ValidationError):
        io_utils.read_text_arg(str(path), "JD")
    assert io_utils.read_text_arg(str(path), "JD", errors="replace").startswith("caf")


def test_read_text_arg_strips_bom_and_reads_stdin(tmp_path, monkeypatch):
    path = tmp_path / "bom.txt"
    path.write_bytes("﻿hello".encode("utf-8"))
    assert io_utils.read_text_arg(str(path), "x") == "hello"
    monkeypatch.setattr(sys, "stdin", io.StringIO("from stdin"))
    assert io_utils.read_text_arg("-", "x") == "from stdin"


@pytest.mark.parametrize("args", [
    ("job", "add", "--text", "{missing}"),
    ("contact", "log-outreach", "--contact", "1", "--kind", "referral", "--channel", "email",
     "--message-file", "{missing}"),
    ("resume", "score", "{missing}", "--judgments", "{missing}"),
])
def test_missing_text_files_exit_1_everywhere(initialised, cli, tmp_path, args):
    missing = str(tmp_path / "missing.txt")
    result = cli(*[arg.replace("{missing}", missing) for arg in args])
    assert result.code == 1, result.out + result.err


# ------------------------------------------------------------------- streams


class _Stream:
    def __init__(self, fail: bool = False):
        self.fail, self.calls = fail, []

    def reconfigure(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise ValueError("buffered")


def test_configure_streams_sets_utf8_on_all_three(monkeypatch):
    streams = [_Stream(), _Stream(), _Stream(fail=True)]
    monkeypatch.setattr(sys, "stdin", streams[0])
    monkeypatch.setattr(sys, "stdout", streams[1])
    monkeypatch.setattr(sys, "stderr", streams[2])
    cli_module._configure_streams()  # the failing stream is skipped, not fatal
    for stream in streams:
        assert stream.calls == [{"encoding": "utf-8", "errors": "replace"}]


def test_configure_streams_ignores_plain_objects(monkeypatch):
    monkeypatch.setattr(sys, "stdin", object())
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    cli_module._configure_streams()


def test_utf8_stdin_survives_a_legacy_code_page(initialised):
    """A note piped as UTF-8 bytes is stored intact even when Python's default I/O is cp1252."""
    env = {**os.environ, **initialised.env, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    jd = ("Senior Frontend Engineer\nCompany: Acme\nLocation: Bengaluru\n"
          "We build React apps for customers across India. Salary ₹20-30 LPA.\n").encode("utf-8")
    added = subprocess.run([sys.executable, str(ENTRY), "job", "add", "--text", "-", "--json"],
                           input=jd, capture_output=True, env=env, timeout=120, check=False)
    assert added.returncode == 0, added.stderr.decode("utf-8", "replace")
    payload = json.loads(added.stdout.decode("utf-8"))
    note = "Recruiter said ₹ budget is fixed – no stretch".encode("utf-8")
    job_id = str(payload["data"]["id"])
    saved = subprocess.run([sys.executable, str(ENTRY), "job", "note", job_id, "--text", "-"],
                           input=note, capture_output=True, env=env, timeout=120, check=False)
    assert saved.returncode == 0, saved.stderr.decode("utf-8", "replace")
    notes = (initialised.workspace / "jobs" / f"{job_id}.notes.md").read_text(encoding="utf-8")
    assert "₹ budget is fixed – no stretch" in notes


# ---------------------------------------------------------------------- caps


def test_caps_bad_config_value_is_a_clear_error(jp_env, cli):
    (jp_env.state).mkdir(parents=True, exist_ok=True)
    (jp_env.state / "config.json").write_text(json.dumps({"daily_caps": {"naukri": "lots"}}), encoding="utf-8")
    result = cli("caps", "check", "naukri", "--json")
    assert result.code == 2 and "daily_caps.naukri must be a whole number" in result.json["error"]


def test_caps_use_waits_for_a_held_lock(jp_env, cli, monkeypatch):
    monkeypatch.setattr(caps, "LOCK_TIMEOUT_SECONDS", 0.2)
    caps.lock_path().parent.mkdir(parents=True, exist_ok=True)
    caps.lock_path().write_text("", encoding="utf-8")
    result = cli("caps", "use", "naukri", "--json")
    assert result.code == 5 and "locked" in result.json["error"]
    assert not caps.caps_path().exists()


def test_caps_use_clears_a_stale_lock(jp_env, cli):
    lock = caps.lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("", encoding="utf-8")
    old = time.time() - caps.LOCK_STALE_SECONDS - 5
    os.utime(lock, (old, old))
    assert cli("caps", "use", "naukri", "--json").json["data"]["used"] == 1
    assert not lock.exists()


# ------------------------------------------------------------- L8 file arguments


@pytest.mark.parametrize("args", [
    ("profile", "import-resume", "{missing}.md"),
    ("profile", "import-extension", "{missing}.json"),
    ("resume", "add", "{missing}.md"),
    ("resume", "ats-preview", "{missing}.md"),
    ("app", "import", "--csv", "{missing}.csv"),
    ("app", "import", "--xlsx", "{missing}.xlsx"),
])
def test_missing_file_arguments_exit_1(initialised, cli, tmp_path, args):
    missing = str(tmp_path / "missing")
    result = cli(*[arg.replace("{missing}", missing) for arg in args])
    assert result.code == 1, result.out + result.err


def test_assess_with_a_vanished_resume_file_is_a_validation_error(initialised, cli, tmp_path):
    from jobpilot import db

    db.insert("resumes", {"label": "gone", "kind": "original", "path": str(tmp_path / "gone.md")})
    jd = tmp_path / "jd.md"
    jd.write_text("Job Title: Engineer\nCompany: Acme\n" + "Build things with React and TypeScript. " * 3,
                  encoding="utf-8")
    assert cli("job", "add", "--text", str(jd)).code == 0
    result = cli("job", "assess", "1", "--json")
    assert result.code == 2 and "resume file is missing" in result.json["error"]


def test_resume_source_reuses_the_profile_reader():
    from jobpilot.jobs import resume_source

    assert not hasattr(resume_source, "read_text") and not hasattr(resume_source, "latest_original")
