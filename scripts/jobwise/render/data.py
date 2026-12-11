"""Resume data: load and validate it, and prefill it from the verified profile.

Resume data follows schemas/resume-data.schema.json. `from_profile` builds the
skeleton (header, roles, education, skills) from facts the user can use in an
application (`user_confirmed`, `resume_extracted`, `source_verified`); bullets and the
summary stay empty for the user, or Claude copying them from the original resume.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import paths, schema
from ..io_utils import require_file
from ..output import ValidationError

SCHEMA_NAME = "resume-data"
USABLE_PROVENANCE = ("user_confirmed", "resume_extracted", "source_verified")
TEMPLATE_DIR = ("templates", "resume")
TEMPLATE_FILE = "jobwise-resume.tex"
EXAMPLE_FILE = "example-resume.json"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
LINK_FACTS = ("links.github", "links.linkedin", "links.portfolio")


def template_dir() -> Path:
    return paths.plugin_root().joinpath(*TEMPLATE_DIR)


def template_path() -> Path:
    return template_dir() / TEMPLATE_FILE


def example_path() -> Path:
    return template_dir() / EXAMPLE_FILE


def validate(data) -> dict:
    """Return ``data`` when it matches the schema; raise ValidationError (exit 2) otherwise."""
    schema.assert_valid(data, SCHEMA_NAME)
    return data


def load(path: str | Path) -> dict:
    file = require_file(path, "resume data")
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"resume data is not valid JSON: {exc.msg} (line {exc.lineno})") from exc
    except UnicodeDecodeError as exc:
        raise ValidationError(f"resume data file is not UTF-8 text: {path}") from exc
    return validate(data)


def load_example() -> dict:
    return load(example_path())


# ----------------------------------------------------------------- from profile


def _usable(facts: list[dict]) -> dict:
    return {f["key"]: f["value"] for f in facts if f.get("provenance") in USABLE_PROVENANCE}


def month_label(value) -> str:
    """'2022-01' -> 'Jan 2022'; other text is kept; empty -> ''."""
    text = str(value or "").strip()
    parts = text.split("-")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit() and 1 <= int(parts[1]) <= 12:
        return f"{MONTHS[int(parts[1]) - 1]} {parts[0]}"
    return text


def _experience(entries) -> list[dict]:
    out = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not entry.get("company") or not entry.get("title"):
            continue
        end = "Present" if entry.get("current") else month_label(entry.get("end"))
        item = {"organisation": str(entry["company"]), "role": str(entry["title"]),
                "start": month_label(entry.get("start")), "end": end, "bullets": []}
        out.append({key: value for key, value in item.items() if value != ""})
    return out


def _education(entries) -> list[dict]:
    out = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not entry.get("institution"):
            continue
        item = {"institution": str(entry["institution"]), "degree": str(entry.get("degree") or "")}
        if entry.get("score_value"):
            raw_scale = entry.get("cgpa_scale") or entry.get("score_scale")
            scale = f"/{raw_scale}" if raw_scale else ""
            item["grade"] = f"{entry.get('score_type') or 'Score'}: **{entry['score_value']}{scale}**"
        if entry.get("year"):
            item["dates"] = str(entry["year"])
        out.append({key: value for key, value in item.items() if value})
    return out


def _skills(values: dict) -> list[dict]:
    names = sorted(key.split(".", 1)[1] for key, value in values.items()
                   if key.startswith("skills.") and value not in (None, False, ""))
    if not names:
        return []
    shown = [_skill_name(values[f"skills.{n}"], n) for n in names]
    return [{"label": "Skills", "items": ", ".join(shown)}]


def _skill_name(value, key: str) -> str:
    """The stored skill name (a string, or {"name": ...}); falls back to the fact key."""
    if isinstance(value, dict) and isinstance(value.get("name"), str):
        value = value["name"]
    text = value if isinstance(value, str) else key
    return text.replace("_", " ")


def from_profile(facts: list[dict]) -> dict:
    """A resume-data skeleton from usable profile facts (bullets and summary left empty)."""
    values = _usable(facts)
    name = values.get("identity.name")
    if not name:
        raise ValidationError("the profile has no usable identity.name: run /jobwise:profile build first")
    header = {"name": str(name)}
    for key, field in (("location.current_city", "location"), ("contact.phone", "phone"),
                       ("contact.email", "email")):
        if values.get(key):
            header[field] = str(values[key])
    links = [{"url": str(values[key])} for key in LINK_FACTS if isinstance(values.get(key), str)]
    if links:
        header["links"] = links
    data = {"version": 1, "meta": {"title": f"{name} - Resume"}, "header": header, "summary": "",
            "skills": _skills(values), "experience": _experience(values.get("experience.entries")),
            "projects": [], "education": _education(values.get("education.entries"))}
    return validate(data)
