"""Resume template rendering: data, LaTeX, Markdown, DOCX, PDF and the `resume` verbs."""

from __future__ import annotations

import importlib.util
import json
import re

import pytest

from conftest import REPO_ROOT
from jobwise import db, paths
from jobwise.render import data as resume_data
from jobwise.render import inline, latex, markdown, pdf

TEMPLATE = REPO_ROOT / "templates" / "resume" / "jobwise-resume.tex"
EXAMPLE = REPO_ROOT / "templates" / "resume" / "example-resume.json"
HAS_DOCX = importlib.util.find_spec("docx") is not None


def example() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def minimal(**extra) -> dict:
    return {"version": 1, "header": {"name": "Alex Morgan"}, **extra}


# ------------------------------------------------------------------- template


def test_template_shows_the_rendered_example():
    # The shipped template must be exactly the example rendered into it.
    assert latex.render(example()) == TEMPLATE.read_text(encoding="utf-8"), \
        "run the renderer on templates/resume/example-resume.json to refresh the template"


def test_template_and_example_are_fictional():
    text = TEMPLATE.read_text(encoding="utf-8") + EXAMPLE.read_text(encoding="utf-8")
    emails = re.findall(r"[\w.+-]+@([\w-]+\.[\w.]+)", text)
    assert emails and all(domain == "example.com" for domain in emails)
    assert "fictional" in text.lower()


def test_template_keeps_its_markers_and_design_system():
    text = TEMPLATE.read_text(encoding="utf-8")
    for marker in (*latex.METADATA, *latex.BODY):
        assert text.count(marker) == 1
    for macro in (r"\newcommand{\resumeheader}", r"\newcommand{\entry}", r"\newcommand{\eduline}",
                  r"\newcommand{\project}", r"\newcommand{\projectplain}", r"\newcommand{\hl}"):
        assert macro in text
    assert text.count("{") == text.count("}")


# --------------------------------------------------------------------- inline


@pytest.mark.parametrize("text,expected", [
    ("cut **4.2s to 1.1s** by caching", r"cut \hl{4.2s to 1.1s} by caching"),
    ("50% & $5 #1 a_b {x} ~3 ^", r"50\% \& \$5 \#1 a\_b \{x\} \textasciitilde{}3 \textasciicircum{}"),
    ("unpaired ** stays", r"unpaired ** stays"),
    ("\\input{/etc/passwd}", r"\textbackslash{}input\{/etc/passwd\}"),
])
def test_latex_inline_escapes_everything(text, expected):
    assert inline.latex(text) == expected


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://x.test/{a}", "https://x.test/\\input", "file:///etc/passwd", ""])
def test_unsafe_urls_are_never_linked(url):
    assert inline.safe_url(url) is None


def test_link_with_unsafe_url_renders_as_text_only():
    content = minimal(header={"name": "A", "links": [{"url": "javascript:alert(1)", "label": "click"}]})
    assert r"\href" not in latex.body(content) and "click" in latex.body(content)


def test_markdown_keeps_bold_and_escapes_structure():
    assert inline.markdown("**3x** faster [link](x) <b>") == r"**3x** faster \[link\](x) \<b\>"


# ---------------------------------------------------------------------- latex


def test_body_renders_every_section_in_order():
    content = {**example(), "extra_sections": [{"title": "Certifications", "items": ["Example Cloud Practitioner"]}]}
    body = latex.body(content)
    order = [body.index(s) for s in (r"\resumeheader{Alex Morgan}", r"\section{Professional Summary}",
                                     r"\section{Technical Skills}", r"\section{Experience}", r"\section{Projects}",
                                     r"\section{Education}", r"\section{Certifications}")]
    assert order == sorted(order)
    assert r"\entry{Northwind Cloud\about{fictional cloud-hosting company}}{Jan 2024 -- Present}" in body
    assert body.count(r"\item") == 8


def test_optional_parts_are_left_out():
    body = latex.body(minimal(projects=[{"name": "Tool"}], education=[{"institution": "Example U"}]))
    assert r"\projectplain{Tool}{}" in body and r"\eduline{Example U}{}" in body
    assert "Summary" not in body and r"\begin{highlights}" not in body


def test_missing_marker_is_a_validation_error(tmp_path):
    broken = tmp_path / "t.tex"
    broken.write_text("\\documentclass{article}\n", encoding="utf-8")
    with pytest.raises(Exception, match="markers"):
        latex.render(minimal(), broken)


# ------------------------------------------------------------------- markdown


def test_markdown_has_the_same_text():
    md = markdown.render(example())
    assert md.startswith("# Alex Morgan\n")
    for bullet in (b for e in example()["experience"] for b in e["bullets"]):
        assert inline.markdown(bullet) in md
    assert "## Education" in md and "Example Institute of Technology" in md


# ---------------------------------------------------------------- from profile


def facts(**values) -> list[dict]:
    return [{"key": k.replace("__", "."), "value": v, "provenance": "resume_extracted"} for k, v in values.items()]


def test_from_profile_builds_a_skeleton():
    content = resume_data.from_profile(facts(
        identity__name="Alex Morgan", contact__email="alex@example.com", links__github="https://github.com/example",
        experience__entries=[{"company": "Example Co", "title": "Engineer", "start": "2022-01", "current": True}],
        education__entries=[{"institution": "Example U", "degree": "B.E.", "score_type": "CGPA",
                             "score_value": "8.1", "cgpa_scale": "10", "year": "2021"}],
        skills__github_actions={"name": "github_actions"}))
    assert content["experience"] == [{"organisation": "Example Co", "role": "Engineer", "start": "Jan 2022",
                                      "end": "Present", "bullets": []}]
    assert content["education"][0]["grade"] == "CGPA: **8.1/10**"
    assert content["skills"] == [{"label": "Skills", "items": "github actions"}]


def test_from_profile_ignores_unverified_facts():
    rows = [{"key": "identity.name", "value": "Guess", "provenance": "ai_inferred"}]
    with pytest.raises(Exception, match="identity.name"):
        resume_data.from_profile(rows)


# ------------------------------------------------------------------------ CLI


def test_template_writes_example_and_refuses_to_overwrite(initialised, cli):
    first = cli("resume", "template", "--json")
    assert first.code == 0, first.out
    path = first.json["data"]["path"]
    assert json.loads(open(path, encoding="utf-8").read())["header"]["name"] == "Alex Morgan"
    assert cli("resume", "template", "--json").code == 1
    assert cli("resume", "template", "--force", "--json").code == 0


def test_render_default_formats_and_register(initialised, cli, tmp_path):
    result = cli("resume", "render", str(EXAMPLE), "--out", str(tmp_path / "out"), "--register", "--label", "main", "--json")
    assert result.code == 0, result.out + result.err
    data = result.json["data"]
    assert set(data["files"]) == {"tex", "md"}
    assert data["registered"]["kind"] == "original" and data["registered"]["path"].endswith(".md")
    assert "resume.render" in [r["action"] for r in db.query("SELECT action FROM audit_events")]


def test_render_bad_format_is_a_usage_error(initialised, cli):
    assert cli("resume", "render", str(EXAMPLE), "--format", "html", "--json").code == 1


def test_render_invalid_data_is_a_validation_error(initialised, cli, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": 1, "header": {}}), encoding="utf-8")
    assert cli("resume", "render", str(bad), "--json").code == 2


def test_pdf_without_engine_points_to_overleaf(initialised, cli, tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "find_engine", lambda: None)
    result = cli("resume", "render", str(EXAMPLE), "--format", "pdf", "--out", str(tmp_path), "--json")
    assert result.code == 0
    assert "tex" in result.json["data"]["files"] and "pdf" not in result.json["data"]["files"]
    assert "Overleaf" in result.json["data"]["skipped"][0]["reason"]


def test_pdf_compiles_with_shell_escape_off(initialised, cli, tmp_path, monkeypatch):
    calls = []

    def fake_run(command, cwd, **kwargs):
        calls.append(command)
        (cwd / "example-resume.pdf").write_bytes(b"%PDF-1.7 fake")

        class Done:
            returncode, stdout, stderr = 0, "", ""
        return Done()

    monkeypatch.setattr(pdf, "find_engine", lambda: ("xelatex", "xelatex"))
    monkeypatch.setattr(pdf.subprocess, "run", fake_run)
    result = cli("resume", "render", str(EXAMPLE), "--format", "pdf", "--out", str(tmp_path), "--json")
    assert result.code == 0, result.out
    assert result.json["data"]["pdf_engine"] == "xelatex" and (tmp_path / "example-resume.pdf").is_file()
    assert "-no-shell-escape" in calls[0]


@pytest.mark.skipif(not HAS_DOCX, reason="python-docx not installed")
def test_docx_holds_the_resume_text(initialised, cli, tmp_path):
    import docx

    result = cli("resume", "render", str(EXAMPLE), "--format", "docx", "--out", str(tmp_path), "--json")
    assert result.code == 0, result.out
    text = "\n".join(p.text for p in docx.Document(result.json["data"]["files"]["docx"]).paragraphs)
    assert "Alex Morgan" in text and "EXPERIENCE" in text and "4.2s to 1.1s" in text and "**" not in text


def test_use_sets_and_clears_the_fixed_resume(initialised, cli, tmp_path):
    cli("resume", "render", str(EXAMPLE), "--out", str(tmp_path), "--register", "--json")
    fixed = cli("resume", "use", "1", "--json")
    assert fixed.code == 0, fixed.out
    config = paths.load_config()
    assert (config["resume_mode"], config["fixed_resume_id"]) == ("fixed", 1)
    assert cli("resume", "use", "--clear", "--json").code == 0
    assert paths.load_config()["resume_mode"] == "tailor" and paths.load_config()["fixed_resume_id"] is None


@pytest.mark.parametrize("args,code", [(("99",), 2), ((), 1), (("1", "--clear"), 1)])
def test_use_rejects_bad_input(initialised, cli, args, code):
    assert cli("resume", "use", *args, "--json").code == code


@pytest.mark.parametrize("key,value,ok", [("resume_mode", "tailor", True), ("resume_mode", "always", False),
                                          ("fixed_resume_id", "3", True), ("fixed_resume_id", "0", False),
                                          ("fixed_resume_id", "null", True)])
def test_config_validates_resume_keys(initialised, cli, key, value, ok):
    assert (cli("config", "set", key, value, "--json").code == 0) is ok


@pytest.mark.parametrize("url", ["https://a.example/^^5cinput^^20/etc/passwd", "https://a.example/$x$",
                                 "https://a.example/?a=1&b=2", "https://a.example/a|b", "https://a.example/é",
                                 "https://a.example/\x07"])
def test_urls_that_tex_could_misread_are_refused(url):
    assert inline.safe_url(url) is None
    body = latex.body(minimal(projects=[{"name": "P", "url": url}],
                              header={"name": "A", "links": [{"url": url, "label": "site"}]}))
    assert "^^" not in body and r"\href" not in body


def test_tilde_and_underscore_are_percent_encoded_in_links():
    body = latex.body(minimal(header={"name": "A", "links": [{"url": "https://a.example/~me/my_page"}]}))
    assert r"\href{https://a.example/\%7Eme/my\%5Fpage}" in body


def test_config_refuses_fixed_mode_without_a_resume(initialised, cli):
    assert cli("config", "set", "resume_mode", "fixed", "--json").code == 2
    assert cli("config", "set", "fixed_resume_id", "7", "--json").code == 0  # allowed while tailoring
    assert cli("config", "set", "resume_mode", "fixed", "--json").code == 2  # resume 7 does not exist
