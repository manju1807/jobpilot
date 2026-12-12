"""Fill templates/resume/jobwise-resume.tex with resume data.

The template's design system stays untouched: only the regions between
``% @jobwise-metadata-begin``/``-end`` and ``% @jobwise-body-begin``/``-end`` are
replaced. Every piece of resume text goes through `inline.latex` (escaped), and every
link through `inline.safe_url`, so resume data cannot run LaTeX commands.
"""

from __future__ import annotations

from pathlib import Path

from ..output import ValidationError
from . import data as resume_data
from . import inline

METADATA = ("% @jobwise-metadata-begin", "% @jobwise-metadata-end")
BODY = ("% @jobwise-body-begin", "% @jobwise-body-end")
SEP = r"\sep"
SECTION_TITLES = {"summary": "Professional Summary", "skills": "Technical Skills", "experience": "Experience",
                  "projects": "Projects", "education": "Education"}


def replace_region(text: str, markers: tuple[str, str], content: str) -> str:
    begin, end = markers
    start, stop = text.find(begin), text.find(end)
    if start < 0 or stop < start:
        raise ValidationError(f"the resume template is missing the {begin} / {end} markers")
    return text[: start + len(begin)] + "\n" + content + text[stop:]


def _date_range(start: str | None, end: str | None) -> str:
    parts = [inline.latex(p) for p in (start, end) if p]
    return " -- ".join(parts)


def _link(url: str | None, label: str | None, *, colour: str = "") -> str:
    target = inline.safe_url(url or "")
    text = inline.latex(label or (inline.shown_url(url) if url else ""))
    if target is None:
        return text
    body = rf"\href{{{inline.latex_url(target)}}}{{{text}}}"
    return rf"{{\color{{{colour}}}{body}}}" if colour else body


def _header(header: dict) -> list[str]:
    first = []
    if header.get("location"):
        first.append(inline.latex(header["location"]))
    if header.get("phone"):
        tel = inline.tel_url(header["phone"])
        first.append(_link(tel, header["phone"]) if tel else inline.latex(header["phone"]))
    if header.get("email"):
        first.append(_link(f"mailto:{header['email']}", header["email"]))
    second = [_link(link["url"], link.get("label")) for link in header.get("links", [])]
    lines = [f"{SEP}\n   ".join(part for part in group) for group in (first, second) if group]
    contact = "\\\\\n   ".join(lines)
    return [rf"\resumeheader{{{inline.latex(header['name'])}}}", f"  {{{contact}}}", ""]


def _section(key: str) -> str:
    return rf"\section{{{SECTION_TITLES[key]}}}"


def _bullets(items: list[str]) -> list[str]:
    if not items:
        return []
    return [r"\begin{highlights}", *(rf"  \item {inline.latex(item)}" for item in items),
            r"\end{highlights}"]


def _experience(entries: list[dict]) -> list[str]:
    lines = [_section("experience")]
    for entry in entries:
        org = inline.latex(entry["organisation"])
        if entry.get("about"):
            org += rf"\about{{{inline.latex(entry['about'])}}}"
        dates = _date_range(entry.get("start"), entry.get("end"))
        location = inline.latex(entry.get("location", ""))
        lines.append(rf"\entry{{{org}}}{{{dates}}}{{{inline.latex(entry['role'])}}}{{{location}}}")
        lines += _bullets(entry.get("bullets", []))
        lines.append("")
    return lines


def _projects(entries: list[dict]) -> list[str]:
    lines = [_section("projects")]
    for entry in entries:
        name, dates = inline.latex(entry["name"]), inline.latex(entry.get("dates", ""))
        target = inline.safe_url(entry.get("url", ""))
        if target:
            label = inline.latex(entry.get("label") or inline.shown_url(target))
            lines.append(rf"\project{{{name}}}{{{inline.latex_url(target)}}}{{{label}}}{{{dates}}}")
        else:
            lines.append(rf"\projectplain{{{name}}}{{{dates}}}")
        lines += _bullets(entry.get("bullets", []))
        lines.append("")
    return lines


def _education(entries: list[dict]) -> list[str]:
    lines = [_section("education")]
    for entry in entries:
        details = [inline.latex(entry[k]) for k in ("degree", "grade") if entry.get(k)]
        if entry.get("dates"):
            details.append(rf"{{\color{{context}}{inline.latex(entry['dates'])}}}")
        joined = f"{SEP} ".join(details)
        lines.append(rf"\eduline{{{inline.latex(entry['institution'])}}}{{{joined}}}")
    lines.append("")
    return lines


def _extra(section: dict) -> list[str]:
    return [rf"\section{{{inline.latex(section['title'])}}}", *_bullets(section["items"]), ""]


def body(data: dict) -> str:
    lines = _header(data["header"])
    if data.get("summary"):
        lines += [_section("summary"), inline.latex(data["summary"]), ""]
    if data.get("skills"):
        lines += [_section("skills"), r"\begin{skills}",
                  *(rf"  \skill{{{inline.latex(s['label'])}}}{{{inline.latex(s['items'])}}}"
                    for s in data["skills"]), r"\end{skills}", ""]
    for key, render in (("experience", _experience), ("projects", _projects), ("education", _education)):
        if data.get(key):
            lines += render(data[key])
    for section in data.get("extra_sections", []):
        lines += _extra(section)
    return "\n".join(lines).rstrip() + "\n"


def metadata(data: dict) -> str:
    meta, name = data.get("meta", {}), data["header"]["name"]
    keywords = ", ".join(inline.latex(k) for k in meta.get("keywords", []))
    fields = [("pdftitle", inline.latex(meta.get("title") or f"{name} - Resume")),
              ("pdfauthor", inline.latex(name)),
              ("pdfsubject", inline.latex(meta.get("subject", ""))),
              ("pdfkeywords", keywords), ("pdflang", "en-US")]
    rows = ",\n".join(f"  {key:<11} = {{{value}}}" for key, value in fields)
    return "\\hypersetup{\n" + rows + "\n}\n"


def render(data: dict, template: Path | None = None) -> str:
    text = (template or resume_data.template_path()).read_text(encoding="utf-8")
    text = replace_region(text, METADATA, metadata(data))
    return replace_region(text, BODY, body(data))
