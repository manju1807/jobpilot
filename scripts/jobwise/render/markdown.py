"""A Markdown copy of resume data.

It holds exactly the text of the LaTeX and DOCX outputs, so `resume score`,
`resume ats-preview` and `resume tailor-check` can read it, and it is easy to diff.
"""

from __future__ import annotations

from . import inline
from .latex import SECTION_TITLES


def _dates(entry: dict) -> str:
    return " – ".join(inline.plain(entry[k]) for k in ("start", "end") if entry.get(k))


def _bullets(items: list[str]) -> list[str]:
    return [f"- {inline.markdown(item)}" for item in items]


def _header(header: dict) -> list[str]:
    contact = [inline.markdown(header[k]) for k in ("location", "phone", "email") if header.get(k)]
    links = [inline.markdown(link.get("label") or inline.shown_url(link["url"])) for link in header.get("links", [])]
    lines = [f"# {inline.markdown(header['name'])}", ""]
    lines += [" | ".join(group) for group in (contact, links) if group]
    return [*lines, ""]


def _experience(entry: dict) -> list[str]:
    title = f"### {inline.markdown(entry['role'])}, {inline.markdown(entry['organisation'])}"
    if entry.get("about"):
        title += f" – {inline.markdown(entry['about'])}"
    meta = " | ".join(part for part in (_dates(entry), inline.markdown(entry.get("location", ""))) if part)
    return [title, *([meta] if meta else []), "", *_bullets(entry.get("bullets", [])), ""]


def _project(entry: dict) -> list[str]:
    title = f"### {inline.markdown(entry['name'])}"
    meta = " | ".join(part for part in (inline.markdown(entry.get("label") or inline.shown_url(entry.get("url", ""))),
                                        inline.markdown(entry.get("dates", ""))) if part)
    return [title, *([meta] if meta else []), "", *_bullets(entry.get("bullets", [])), ""]


def _education(entry: dict) -> str:
    parts = [inline.markdown(entry[k]) for k in ("institution", "degree", "grade", "dates") if entry.get(k)]
    return "- " + " | ".join(parts)


def render(data: dict) -> str:
    lines = _header(data["header"])
    if data.get("summary"):
        lines += [f"## {SECTION_TITLES['summary']}", "", inline.markdown(data["summary"]), ""]
    if data.get("skills"):
        lines += [f"## {SECTION_TITLES['skills']}", ""]
        lines += [f"- **{inline.markdown(s['label'])}:** {inline.markdown(s['items'])}" for s in data["skills"]]
        lines.append("")
    if data.get("experience"):
        lines += [f"## {SECTION_TITLES['experience']}", ""]
        for entry in data["experience"]:
            lines += _experience(entry)
    if data.get("projects"):
        lines += [f"## {SECTION_TITLES['projects']}", ""]
        for entry in data["projects"]:
            lines += _project(entry)
    if data.get("education"):
        lines += [f"## {SECTION_TITLES['education']}", "", *(_education(e) for e in data["education"]), ""]
    for section in data.get("extra_sections", []):
        lines += [f"## {inline.markdown(section['title'])}", "", *_bullets(section["items"]), ""]
    return "\n".join(lines).rstrip() + "\n"
