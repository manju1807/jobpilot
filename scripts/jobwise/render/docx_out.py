"""An ATS-safe DOCX of resume data: one column, real text, standard bullet style.

Uses python-docx through `deps.require` (installed on demand under uv). Colours and
sizes follow the LaTeX template so both outputs look like one design.
"""

from __future__ import annotations

from pathlib import Path

from .. import deps
from . import inline
from .latex import SECTION_TITLES

FONT = "Calibri"
BODY_PT, NAME_PT, HEADING_PT, SMALL_PT = 10, 20, 11, 9
ACCENT, COMPANY, CONTEXT = "1F3A5F", "1D4ED8", "475569"
MARGIN_INCHES = 0.5


def _runs(paragraph, text: str, *, colour: str | None = None, bold_all: bool = False, size: float | None = None):
    shared = deps.require("docx", "python-docx").shared
    for part, bold in inline.segments(inline.one_line(text)):
        run = paragraph.add_run(part)
        run.bold = bold or bold_all
        if colour:
            run.font.color.rgb = shared.RGBColor.from_string(colour)
        if size:
            run.font.size = shared.Pt(size)
    return paragraph


def _tight(paragraph, after: float = 1):
    shared = deps.require("docx", "python-docx").shared
    paragraph.paragraph_format.space_before = shared.Pt(0)
    paragraph.paragraph_format.space_after = shared.Pt(after)
    return paragraph


def _heading(document, title: str):
    paragraph = _tight(document.add_paragraph(), 2)
    paragraph.paragraph_format.space_before = deps.require("docx", "python-docx").shared.Pt(6)
    _runs(paragraph, title.upper(), colour=ACCENT, bold_all=True, size=HEADING_PT)


def _bullets(document, items: list[str]):
    for item in items:
        _runs(_tight(document.add_paragraph(style="List Bullet")), item)


def _two_sided(document, left: str, right: str, *, left_colour: str | None, bold: bool):
    paragraph = _tight(document.add_paragraph())
    _runs(paragraph, left, colour=left_colour, bold_all=bold)
    if right:
        paragraph.add_run("    ")
        _runs(paragraph, right, colour=CONTEXT)


def _setup(document):
    shared = deps.require("docx", "python-docx").shared
    style = document.styles["Normal"]
    style.font.name, style.font.size = FONT, shared.Pt(BODY_PT)
    for section in document.sections:
        for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(section, side, shared.Inches(MARGIN_INCHES))


def _header(document, header: dict):
    enum = deps.require("docx", "python-docx").enum.text
    name = _tight(document.add_paragraph(), 2)
    name.alignment = enum.WD_ALIGN_PARAGRAPH.CENTER
    _runs(name, header["name"], colour=ACCENT, bold_all=True, size=NAME_PT)
    contact = [header[k] for k in ("location", "phone", "email") if header.get(k)]
    links = [link.get("label") or inline.shown_url(link["url"]) for link in header.get("links", [])]
    for group in (contact, links):
        if group:
            line = _tight(document.add_paragraph())
            line.alignment = enum.WD_ALIGN_PARAGRAPH.CENTER
            _runs(line, " | ".join(group), size=SMALL_PT)


def _body(document, data: dict):
    if data.get("summary"):
        _heading(document, SECTION_TITLES["summary"])
        _runs(_tight(document.add_paragraph()), data["summary"])
    if data.get("skills"):
        _heading(document, SECTION_TITLES["skills"])
        for skill in data["skills"]:
            paragraph = _tight(document.add_paragraph())
            _runs(paragraph, f"{skill['label']}: ", colour=ACCENT, bold_all=True)
            _runs(paragraph, skill["items"])
    if data.get("experience"):
        _heading(document, SECTION_TITLES["experience"])
        for entry in data["experience"]:
            org = entry["organisation"] + (f" – {entry['about']}" if entry.get("about") else "")
            dates = " – ".join(entry[k] for k in ("start", "end") if entry.get(k))
            _two_sided(document, org, dates, left_colour=COMPANY, bold=True)
            _two_sided(document, entry["role"], entry.get("location", ""), left_colour=None, bold=True)
            _bullets(document, entry.get("bullets", []))
    if data.get("projects"):
        _heading(document, SECTION_TITLES["projects"])
        for entry in data["projects"]:
            label = entry.get("label") or inline.shown_url(entry.get("url", ""))
            _two_sided(document, " | ".join(p for p in (entry["name"], label) if p), entry.get("dates", ""),
                       left_colour=COMPANY, bold=False)
            _bullets(document, entry.get("bullets", []))
    if data.get("education"):
        _heading(document, SECTION_TITLES["education"])
        for entry in data["education"]:
            parts = [entry[k] for k in ("institution", "degree", "grade", "dates") if entry.get(k)]
            _runs(_tight(document.add_paragraph()), " | ".join(parts))
    for section in data.get("extra_sections", []):
        _heading(document, section["title"])
        _bullets(document, section["items"])


def write(data: dict, target: Path) -> Path:
    docx = deps.require("docx", "python-docx")
    document = docx.Document()
    _setup(document)
    core = document.core_properties
    core.title = inline.plain(data.get("meta", {}).get("title") or f"{data['header']['name']} - Resume")
    core.author = inline.plain(data["header"]["name"])
    _header(document, data["header"])
    _body(document, data)
    document.save(str(target))
    return target
