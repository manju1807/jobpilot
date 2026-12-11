"""`job import`: bulk job intake from a URL list or a CSV (in-process; urllib mocked)."""

from __future__ import annotations

import shutil

import pytest

from conftest import REPO_ROOT
from job_fakes import install_urlopen
from jobwise import db
from jobwise.jobs import bulk

JDS = REPO_ROOT / "skill-evals" / "fixtures" / "jds"
FRONTEND = "frontend-senior-bengaluru.md"
BACKEND = "backend-remote-usd.md"
PUBLIC_URL = "https://careers.example.org/jobs/42"
JD_HTML = ("<html><body><h1>Platform Engineer</h1><p>Example Platform Co is hiring a Platform Engineer "
           "in Pune to run Kubernetes, Terraform and Python services. 3-6 years experience.</p></body></html>")


@pytest.fixture
def import_dir(tmp_path):
    folder = tmp_path / "import"
    folder.mkdir()
    for name in (FRONTEND, BACKEND):
        shutil.copy(JDS / name, folder / name)
    return folder


def write(folder, name: str, text: str):
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def run_import(cli, path, *extra: str) -> dict:
    result = cli("job", "import", str(path), *extra, "--json")
    assert result.code == 0, result.out + result.err
    return result.json["data"]


def job_count() -> int:
    return db.query("SELECT COUNT(*) AS n FROM jobs")[0]["n"]


def test_csv_with_jd_files_adds_jobs_and_audits_once(initialised, cli, import_dir):
    # Arrange
    csv_path = write(import_dir, "jobs.csv", f"url,company,jd_file\n,,{FRONTEND}\n,Example Remote,{BACKEND}\n")

    # Act
    data = run_import(cli, csv_path)

    # Assert
    assert [entry["row"] for entry in data["added"]] == [2, 3]
    assert data["added"][1]["company"] == "Example Remote"
    assert data["skipped"] == [] and data["failed"] == [] and job_count() == 2
    assert (initialised.workspace / "jobs" / "1.md").is_file()
    actions = [row["action"] for row in db.query("SELECT action FROM audit_events ORDER BY id")]
    assert actions.count("job.import") == 1


def test_dry_run_plans_without_saving_or_fetching(initialised, cli, import_dir, monkeypatch):
    calls = install_urlopen(monkeypatch, {})
    csv_path = write(import_dir, "jobs.csv", f"url,jd_file\n,{FRONTEND}\n{PUBLIC_URL},\n")

    data = run_import(cli, csv_path, "--fetch", "--dry-run")

    assert data["dry_run"] is True
    assert [(row["row"], row["action"]) for row in data["plan"]] == [(2, "file"), (3, "fetch")]
    assert calls == [] and job_count() == 0


def test_url_list_fetches_only_with_flag(initialised, cli, import_dir, monkeypatch):
    calls = install_urlopen(monkeypatch, {PUBLIC_URL: (JD_HTML, "text/html")})
    path = write(import_dir, "urls.txt", f"# my saved jobs\n\n{PUBLIC_URL}\n")

    without = run_import(cli, path)
    assert without["skipped"][0]["reason"] == bulk.REASON_NEEDS_FETCH and calls == []

    with_fetch = run_import(cli, path, "--fetch")
    assert len(with_fetch["added"]) == 1 and with_fetch["added"][0]["row"] == 3
    assert [call["url"] for call in calls] == [PUBLIC_URL]


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/123", "https://naukri.com/job-listings-x",
                                 "https://in.linkedin.com/jobs/view/9"])
def test_linkedin_and_naukri_are_never_fetched(initialised, cli, import_dir, monkeypatch, url):
    calls = install_urlopen(monkeypatch, {url: (JD_HTML, "text/html")})
    path = write(import_dir, "urls.txt", url + "\n")

    data = run_import(cli, path, "--fetch")

    assert data["skipped"][0]["reason"] == bulk.REASON_NO_FETCH_HOST
    assert calls == [] and job_count() == 0


def test_bad_rows_are_reported_and_do_not_stop_the_batch(initialised, cli, import_dir, monkeypatch):
    install_urlopen(monkeypatch, {})  # every fetch fails with HTTP 404
    write(import_dir, "short.md", "Too short.")
    text = (f"url,jd_file\nftp://example.org/job,\n,missing.md\n,short.md\n{PUBLIC_URL},\n"
            f"{PUBLIC_URL},\n,{FRONTEND}\n,\n")
    csv_path = write(import_dir, "jobs.csv", text)

    data = run_import(cli, csv_path, "--fetch")

    reasons = {row["row"]: row["reason"] for row in data["skipped"]}
    assert reasons[2] == bulk.REASON_NOT_HTTP
    assert reasons[3].startswith(bulk.REASON_NO_JD_FILE)
    assert reasons[6] == bulk.REASON_DUPLICATE
    failed = {row["row"]: row["error"] for row in data["failed"]}
    assert set(failed) == {4, 5} and "too short" in failed[4] and "HTTP 404" in failed[5]
    assert [entry["row"] for entry in data["added"]] == [7]


def test_reimport_reports_existing_jobs(initialised, cli, import_dir):
    csv_path = write(import_dir, "jobs.csv", f"jd_file\n{FRONTEND}\n")
    first = run_import(cli, csv_path)

    again = run_import(cli, csv_path)

    assert again["added"] == [] and again["existing"][0]["id"] == first["added"][0]["id"]
    assert job_count() == 1


def test_limit_caps_processed_rows(initialised, cli, import_dir):
    csv_path = write(import_dir, "jobs.csv", f"jd_file\n{FRONTEND}\n{BACKEND}\n")

    data = run_import(cli, csv_path, "--limit", "1")

    assert data["rows"] == 2 and data["not_processed"] == 1 and len(data["added"]) == 1


@pytest.mark.parametrize("limit", ["0", str(bulk.MAX_IMPORT_LIMIT + 1)])
def test_limit_out_of_range_is_a_usage_error(initialised, cli, import_dir, limit):
    path = write(import_dir, "urls.txt", PUBLIC_URL + "\n")
    assert cli("job", "import", str(path), "--limit", limit, "--json").code == 1


@pytest.mark.parametrize("name,text", [
    ("jobs.csv", "company,title\nExample,Engineer\n"),  # neither url nor jd_file column
    ("empty.txt", "# nothing here\n\n"),
])
def test_unusable_files_are_usage_errors(initialised, cli, import_dir, name, text):
    result = cli("job", "import", str(write(import_dir, name, text)), "--json")
    assert result.code == 1 and result.json["ok"] is False


def test_missing_file_is_a_usage_error(initialised, cli, tmp_path):
    assert cli("job", "import", str(tmp_path / "nope.csv"), "--json").code == 1


def test_needs_init(jp_env, cli, import_dir):
    path = write(import_dir, "urls.txt", PUBLIC_URL + "\n")
    assert cli("job", "import", str(path), "--json").code == 4


# ------------------------------------------------------------- review hardening


@pytest.mark.parametrize("url", ["https://www.linkedin.com./jobs/view/1", "https://LinkedIn.com./x",
                                 "https://lnkd.in/abc123", "https://www.naukri.com./job-listings-1"])
def test_no_fetch_hosts_ignore_case_and_trailing_dot(initialised, cli, import_dir, monkeypatch, url):
    calls = install_urlopen(monkeypatch, {url: (JD_HTML, "text/html")})
    path = write(import_dir, "urls.txt", url + "\n")

    data = run_import(cli, path, "--fetch")

    assert data["skipped"][0]["reason"] == bulk.REASON_NO_FETCH_HOST and calls == []


@pytest.mark.parametrize("target", ["https://www.linkedin.com/jobs/view/1", "https://naukri.com./job"])
def test_redirect_to_a_no_fetch_host_is_refused(target):
    from jobwise.jobs import fetch
    from jobwise.output import ValidationError

    handler = fetch._CheckedRedirects(fetch._Deadline(30, bulk.NO_FETCH_HOSTS))  # noqa: SLF001

    with pytest.raises(ValidationError, match="never fetched"):
        handler.redirect_request(None, None, 302, "Found", {}, target)


def test_fetch_refuses_a_denied_host_before_any_lookup(monkeypatch):
    from jobwise.jobs import fetch
    from jobwise.output import ValidationError

    calls = install_urlopen(monkeypatch, {})
    with pytest.raises(ValidationError, match="never fetched"):
        fetch.fetch("https://in.linkedin.com/jobs/1", deny_hosts=bulk.NO_FETCH_HOSTS)
    assert calls == []


def test_jd_file_outside_the_csv_folder_is_never_read(initialised, cli, import_dir, tmp_path):
    secret = tmp_path / "secret.md"
    secret.write_text("SECRET " * 40, encoding="utf-8")
    text = f"jd_file\n../secret.md\n{secret}\nsub/../{FRONTEND}\n"
    csv_path = write(import_dir, "jobs.csv", text)

    data = run_import(cli, csv_path)

    reasons = {row["row"]: row["reason"] for row in data["skipped"]}
    assert reasons == {2: bulk.REASON_JD_OUTSIDE, 3: bulk.REASON_JD_OUTSIDE}
    assert [entry["row"] for entry in data["added"]] == [4]
    assert not db.query("SELECT id FROM jobs WHERE jd_text LIKE '%SECRET%'")


def test_jd_file_link_pointing_outside_is_refused(initialised, cli, import_dir, tmp_path):
    secret = tmp_path / "secret.md"
    secret.write_text("SECRET " * 40, encoding="utf-8")
    try:
        (import_dir / "link.md").symlink_to(secret)
    except OSError:
        pytest.skip("creating symlinks needs extra rights on this system")
    csv_path = write(import_dir, "jobs.csv", "jd_file\nlink.md\n")

    data = run_import(cli, csv_path)

    assert data["skipped"][0]["reason"] == bulk.REASON_JD_OUTSIDE and job_count() == 0


def test_unknown_csv_source_falls_back_to_the_url(initialised, cli, import_dir):
    csv_path = write(import_dir, "jobs.csv",
                     f"url,source,jd_file\nhttps://boards.greenhouse.io/example/jobs/1,evil source,{FRONTEND}\n"
                     f",LEVER,{BACKEND}\n")

    data = run_import(cli, csv_path)

    sources = [db.get("jobs", entry["id"])["source"] for entry in data["added"]]
    assert sources == ["greenhouse", "lever"]
