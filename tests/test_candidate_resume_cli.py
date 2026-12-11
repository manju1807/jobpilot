"""`resume` CLI verbs: add, list, score, ats-preview, tailor-check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jobpilot import db
from pdf_builder import build_pdf

FIXTURES = Path(__file__).parent / "fixtures"
BASIC = FIXTURES / "resume_basic.md"
TAILORED_OK = FIXTURES / "resume_tailored_ok.md"
FABRICATED = FIXTURES / "resume_tailored_fabricated.md"


def _add_job(workspace: Path, jd_text: str | None = None) -> int:
    conn = db.connect(workspace)
    try:
        job_id = db.insert("jobs", {
            "source": "manual", "company": "Fictional Fintech", "title": "Frontend Engineer",
            "jd_text": jd_text if jd_text is not None else (FIXTURES / "jd_frontend.md").read_text(encoding="utf-8"),
            "first_seen": db.utc_now(), "last_seen": db.utc_now()}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    return job_id


def test_add_and_list(initialised, cli):
    result = cli("resume", "add", str(BASIC), "--label", "Main", "--json")
    assert result.code == 0, result.out
    row = result.json["data"]
    assert row["created"] and row["label"] == "Main" and len(row["sha256"]) == 64
    again = cli("resume", "add", str(BASIC), "--json").json["data"]
    assert not again["created"] and again["id"] == row["id"]
    listed = cli("resume", "list", "--json").json["data"]
    assert [r["id"] for r in listed] == [row["id"]]
    assert "Main" in cli("resume", "list").out


def test_add_tailored_needs_parent_and_valid_job(initialised, cli):
    assert cli("resume", "add", str(TAILORED_OK), "--kind", "tailored").code == 2
    cli("resume", "add", str(BASIC))
    assert cli("resume", "add", str(TAILORED_OK), "--kind", "tailored", "--parent", "1", "--job", "99").code == 2
    job_id = _add_job(initialised.workspace)
    result = cli("resume", "add", str(TAILORED_OK), "--kind", "tailored", "--parent", "1",
                 "--job", str(job_id), "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["parent_id"] == 1 and data["job_id"] == job_id
    assert Path(data["path"]).parent == initialised.workspace / "resumes" / "tailored"


def test_add_never_overwrites_a_different_file_with_the_same_name(initialised, cli, tmp_path):
    first = tmp_path / "a" / "cv.md"
    second = tmp_path / "b" / "cv.md"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_text(BASIC.read_text(encoding="utf-8"), encoding="utf-8")
    second.write_text(BASIC.read_text(encoding="utf-8") + "\nextra", encoding="utf-8")
    one = cli("resume", "add", str(first), "--json").json["data"]["path"]
    two = cli("resume", "add", str(second), "--json").json["data"]["path"]
    assert one != two and Path(one).read_text(encoding="utf-8") != Path(two).read_text(encoding="utf-8")


def test_add_list_need_init(cli):
    assert cli("resume", "list").code == 4


def test_score_path_without_init(cli):
    result = cli("resume", "score", str(BASIC), "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["max_points"] == 80 and len(data["top_fixes"]) <= 5
    assert {c["id"] for c in data["categories"]} == {"ats", "structure", "contact", "impact", "skills",
                                                     "extras", "language"}
    human = cli("resume", "score", str(BASIC))
    assert "Resume score:" in human.out and "Top fixes:" in human.out


def test_score_by_id_with_jd_and_judgments(initialised, cli, tmp_path):
    cli("resume", "add", str(BASIC))
    job_id = _add_job(initialised.workspace)
    judgments = tmp_path / "j.json"
    judgments.write_text(json.dumps({"impact_quality": {"score": 4, "note": "clear"}, "H1": 3, "H2": 2}),
                         encoding="utf-8")
    result = cli("resume", "score", "1", "--jd", str(job_id), "--judgments", str(judgments), "--json")
    assert result.code == 0, result.out
    data = result.json["data"]
    assert data["jd_included"] and data["max_points"] == 100
    assert data["judgments_pending"] == []
    assert data["jd_match"]["score"] is not None
    inline = cli("resume", "score", "1", "--judgments", '{"D3": 5}', "--json")
    assert inline.code == 0


def test_score_errors(initialised, cli):
    cli("resume", "add", str(BASIC))
    assert cli("resume", "score", "7").code == 2
    assert cli("resume", "score", "1", "--jd", "5").code == 2
    assert cli("resume", "score", "1", "--judgments", '{"D3": 9}').code == 2
    assert cli("resume", "score", "1", "--judgments", "{bad").code == 2
    assert cli("resume", "score", "1", "--judgments", "missing.json").code == 1  # missing file: usage
    empty_job = _add_job(initialised.workspace, jd_text="")
    assert cli("resume", "score", "1", "--jd", str(empty_job)).code == 2


def test_score_id_without_init_is_an_error(cli):
    assert cli("resume", "score", "1").code in (2, 4)


def test_ats_preview_markdown(cli):
    result = cli("resume", "ats-preview", str(BASIC), "--json")
    assert result.code == 0
    data = result.json["data"]
    assert data["contact"]["email"] == "meera.kulkarni@example.com"
    assert data["experience"][0]["company"] == "Lumen Ledger Labs"
    assert "react" in data["skills"] and data["parse_gate_passed"]
    assert "--- extracted text ---" in cli("resume", "ats-preview", str(BASIC)).out


def test_ats_preview_pdf(cli, tmp_path):
    pytest.importorskip("pdfminer")
    pdf = build_pdf(tmp_path / "cv.pdf", BASIC.read_text(encoding="utf-8").splitlines())
    data = cli("resume", "ats-preview", str(pdf), "--json").json["data"]
    assert data["kind"] == "pdf" and data["pages"] == 1
    assert data["contact"]["phone"] == "+91 90000 11111"


def test_ats_preview_docx_header_warning(cli, tmp_path):
    docx = pytest.importorskip("docx")
    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "hidden.person@example.com | +91 90000 55555"
    for line in BASIC.read_text(encoding="utf-8").splitlines()[3:]:
        document.add_paragraph(line)
    target = tmp_path / "cv.docx"
    document.save(target)
    data = cli("resume", "ats-preview", str(target), "--json").json["data"]
    assert not data["parse_gate_passed"]
    assert any("header" in w for w in data["warnings"])


def test_tailor_check_ok_and_fabricated(cli):
    ok = cli("resume", "tailor-check", str(BASIC), str(TAILORED_OK), "--json")
    assert ok.code == 0 and ok.json["data"]["ok"]
    bad = cli("resume", "tailor-check", str(BASIC), str(FABRICATED), "--json")
    assert bad.code == 2
    assert not bad.json["ok"] and bad.json["error"]
    types = {c["type"] for c in bad.json["data"]["unsupported_claims"]}
    assert types == {"number", "date", "skill", "employer", "title"}
    human = cli("resume", "tailor-check", str(BASIC), str(FABRICATED))
    assert human.code == 2 and "unsupported claim" in human.out


def test_tailor_check_uses_confirmed_facts(initialised, cli, tmp_path):
    cli("resume", "add", str(BASIC))
    tailored = tmp_path / "t.md"
    tailored.write_text(BASIC.read_text(encoding="utf-8").replace("Languages: JavaScript",
                                                                  "Languages: Go, JavaScript"), encoding="utf-8")
    assert cli("resume", "tailor-check", "1", str(tailored)).code == 2
    cli("profile", "set-fact", "skills.go", '{"name": "go"}', "--provenance", "ai_inferred")
    assert cli("resume", "tailor-check", "1", str(tailored)).code == 2
    cli("profile", "confirm", "skills.go")
    assert cli("resume", "tailor-check", "1", str(tailored)).code == 0
