"""Convert between candidate facts and the autofill extension's v2 backup file.

Backup shape: ``{format: "job-autofill-india", version: 2, exported_at, profile, qa_bank}``.
Inner field names follow the extension's `Profile` type; every profile leaf is a string
except `education` (a list of objects), `preferences.preferred_locations` (a list of
strings) and `extra` (a string map). Compensation amounts are lakhs per annum (LPA).

* `backup_to_facts(data)` validates a backup the same way the extension's import does,
  sanitises it, and returns ``(facts, qa_bank)``.
* `facts_to_backup(facts, qa_bank)` builds a backup the extension's import accepts,
  using only trusted facts (never `ai_inferred` or `unknown`).
* `merge_qa_bank(existing, incoming)` merges by `label_variants` overlap and never drops
  an existing entry.
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from typing import Any

from ..output import ValidationError
from ..scoring import jdmatch
from .extract import skill_slug

FORMAT = "job-autofill-india"
VERSION = 2
MAX_QA = 2000
MAX_TEXT = 5000
MAX_COVER = 20000
MAX_EDU = 20
MAX_EXTRA = 500
MAX_IMPORT_BYTES = 1024 * 1024
QA_TYPES = ("text", "textarea", "select", "radio", "checkbox", "combobox", "number", "date")
EXTRA_KEY_RE = re.compile(r"^[\w.\[\]-]{1,80}$")
FORBIDDEN_KEYS = {"__proto__", "constructor", "prototype"}
MONTHS_PER_YEAR = 12

# (extension section, field) -> fact key, for plain string fields.
TEXT_FIELDS = {
    ("personal", "first_name"): "identity.first_name",
    ("personal", "middle_name"): "identity.middle_name",
    ("personal", "last_name"): "identity.last_name",
    ("personal", "full_name"): "identity.name",
    ("personal", "preferred_name"): "identity.preferred_name",
    ("personal", "date_of_birth"): "personal.date_of_birth",
    ("personal", "gender"): "personal.gender",
    ("personal", "marital_status"): "personal.marital_status",
    ("personal", "nationality"): "personal.nationality",
    ("personal", "fathers_name"): "personal.fathers_name",
    ("contact", "email"): "contact.email",
    ("contact", "phone_country_code"): "contact.phone_country_code",
    ("contact", "phone"): "contact.phone",
    ("contact", "alternate_phone"): "contact.alternate_phone",
    ("contact", "current_city"): "location.current_city",
    ("contact", "current_state"): "location.current_state",
    ("contact", "country"): "location.country",
    ("contact", "address_line1"): "address.line1",
    ("contact", "address_line2"): "address.line2",
    ("contact", "pincode"): "address.pincode",
    ("contact", "hometown"): "address.hometown",
    ("contact", "permanent_address"): "address.permanent",
    ("contact", "linkedin_url"): "links.linkedin",
    ("contact", "github_url"): "links.github",
    ("contact", "portfolio_url"): "links.portfolio",
    ("experience", "current_company"): "experience.current_company",
    ("experience", "current_designation"): "experience.current_title",
    ("experience", "current_industry"): "experience.current_industry",
    ("notice", "notice_period"): "notice.period",
    ("notice", "last_working_day"): "notice.last_working_day",
    ("preferences", "work_mode"): "preferences.work_mode",
    ("screening", "how_heard"): "screening.how_heard",
    ("screening", "disability"): "screening.disability",
}
# Yes/No fields, stored as booleans.
YES_NO_FIELDS = {
    ("compensation", "expected_ctc_negotiable"): "compensation.expected_ctc_negotiable",
    ("notice", "notice_negotiable"): "notice.negotiable",
    ("notice", "offer_in_hand"): "notice.offer_in_hand",
    ("preferences", "willing_to_relocate"): "preferences.willing_to_relocate",
    ("preferences", "office_ok"): "preferences.office_ok",
    ("preferences", "shift_ok"): "preferences.shift_ok",
    ("preferences", "night_shift_ok"): "preferences.night_shift_ok",
    ("preferences", "travel_ok"): "preferences.travel_ok",
    ("preferences", "contract_ok"): "preferences.contract_ok",
    ("screening", "work_authorized_india"): "screening.work_authorized_india",
    ("screening", "requires_sponsorship"): "screening.requires_sponsorship",
    ("screening", "over_18"): "screening.over_18",
    ("screening", "background_check_ok"): "screening.background_check_ok",
    ("screening", "previously_employed_here"): "screening.previously_employed_here",
    ("screening", "relatives_at_company"): "screening.relatives_at_company",
}
# Amounts in LPA, stored as numbers.
LPA_FIELDS = {
    ("compensation", "current_ctc_lpa"): "compensation.current_ctc_lpa",
    ("compensation", "current_fixed_lpa"): "compensation.current_fixed_lpa",
    ("compensation", "current_variable_lpa"): "compensation.current_variable_lpa",
    ("compensation", "expected_ctc_lpa"): "compensation.expected_ctc_lpa",
}
# Years in the extension, months in facts.
YEARS_FIELDS = {
    ("experience", "total_experience_years"): "experience.total_months",
    ("experience", "relevant_experience_years"): "experience.relevant_months",
}
EDU_FIELDS = ("level", "degree", "specialization", "institution", "board_university",
              "year_of_passing", "score_type", "score_value", "cgpa_scale")
EDU_TO_FACT = {"specialization": "field", "year_of_passing": "year"}
SECTIONS = ("personal", "contact", "experience", "compensation", "notice", "preferences", "screening")


def _all_fields() -> dict[tuple[str, str], str]:
    return {**TEXT_FIELDS, **YES_NO_FIELDS, **LPA_FIELDS, **YEARS_FIELDS,
            ("experience", "skills"): "skills.*", ("preferences", "preferred_locations"): "preferences.locations"}


def profile_template() -> dict[str, Any]:
    """An empty extension profile with every known field."""
    profile: dict[str, Any] = {section: {} for section in SECTIONS}
    for section, name in _all_fields():
        profile[section][name] = [] if name == "preferred_locations" else ""
    profile["education"] = []
    profile["default_cover_letter"] = ""
    profile["extra"] = {}
    return profile


# ------------------------------------------------------------------ validation


def validate_backup(data: Any) -> list[str]:
    """Problems that would make the extension reject this backup (empty list = valid)."""
    if not isinstance(data, dict):
        return ["File is not a JSON object."]
    problems = []
    if "format" in data and data["format"] != FORMAT:
        problems.append(f'"format" must be "{FORMAT}".')
    if "version" in data and data["version"] != VERSION:
        problems.append(f'"version" must be {VERSION}.')
    if not isinstance(data.get("profile"), dict):
        problems.append('Missing "profile" object.')
    qa_bank = data.get("qa_bank")
    if qa_bank is not None:
        problems.extend(_qa_problems(qa_bank))
    return problems


def _qa_problems(qa_bank: Any) -> list[str]:
    if not isinstance(qa_bank, list):
        return ['"qa_bank" must be an array.']
    if len(qa_bank) > MAX_QA:
        return [f"qa_bank has more than {MAX_QA} entries."]
    for entry in qa_bank:
        if not isinstance(entry, dict) or not isinstance(entry.get("label_variants"), list) \
                or not isinstance(entry.get("answer"), str):
            return ["Each qa_bank entry needs label_variants (array) and answer (string)."]
    return []


def _scalar(value: Any) -> bool:
    """True for the leaf types the extension keeps (string, number, boolean)."""
    return isinstance(value, (str, int, float, bool))


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)[:limit].strip()


# ----------------------------------------------------------------------- import


def backup_to_facts(data: Any) -> tuple[dict[str, Any], list[dict]]:
    """Validate and convert a backup into (facts, sanitised qa_bank)."""
    problems = validate_backup(data)
    if problems:
        raise ValidationError("not a valid extension backup: " + " ".join(problems),
                              data={"problems": problems})
    profile = data["profile"]
    facts: dict[str, Any] = {}
    facts.update(_section_facts(profile))
    facts.update(_skill_facts(_get(profile, "experience", "skills")))
    facts.update(_education_facts(profile.get("education")))
    facts.update(_misc_facts(profile))
    return {k: v for k, v in facts.items() if v not in (None, "", [], {})}, sanitize_qa_bank(data.get("qa_bank"))


def _get(profile: dict, section: str, name: str) -> Any:
    block = profile.get(section)
    value = block.get(name) if isinstance(block, dict) else None
    return value if _scalar(value) or isinstance(value, list) else None


def _section_facts(profile: dict) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    for (section, name), key in TEXT_FIELDS.items():
        value = _get(profile, section, name)
        if value is not None and not isinstance(value, list) and _text(value):
            facts[key] = _text(value)
    for (section, name), key in YES_NO_FIELDS.items():
        facts[key] = _yes_no_to_bool(_get(profile, section, name))
    for (section, name), key in LPA_FIELDS.items():
        facts[key] = _number(_get(profile, section, name))
    for (section, name), key in YEARS_FIELDS.items():
        years = _number(_get(profile, section, name))
        facts[key] = round(years * MONTHS_PER_YEAR) if years is not None else None
    return facts


def _misc_facts(profile: dict) -> dict[str, Any]:
    locations = _get(profile, "preferences", "preferred_locations")
    if isinstance(locations, str):
        locations = locations.split(",")
    cleaned = [_text(item, 200) for item in (locations or []) if _scalar(item) and _text(item, 200)]
    extra = profile.get("extra") if isinstance(profile.get("extra"), dict) else {}
    safe_extra = {k: _text(v) for k, v in list(extra.items())[:MAX_EXTRA]
                  if EXTRA_KEY_RE.match(str(k)) and k not in FORBIDDEN_KEYS and _scalar(v)}
    cover = profile.get("default_cover_letter")
    return {
        "preferences.locations": cleaned[:50],
        "extension.extra": {k: v for k, v in safe_extra.items() if v},
        "documents.default_cover_letter": _text(cover, MAX_COVER) if _scalar(cover) else None,
    }


def _yes_no_to_bool(value: Any) -> bool | None:
    text = _text(value).lower() if value is not None else ""
    return {"yes": True, "no": False, "true": True, "false": False}.get(text)


def _number(value: Any) -> float | int | None:
    if value is None or isinstance(value, (bool, list)):
        return None
    try:
        number = float(str(value).replace(",", "").strip())
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


def _skill_facts(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        return {}
    facts = {}
    for item in re.split(r"[,;\n|]", raw):
        name = jdmatch.canonical(item) if item.strip() else ""
        if name:
            facts[f"skills.{skill_slug(name)}"] = {"name": name, "where": "extension"}
    return facts


def _education_facts(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, list):
        return {}
    entries = []
    for item in [entry for entry in raw if isinstance(entry, dict)][:MAX_EDU]:
        entry = {EDU_TO_FACT.get(name, name): _text(item[name]) for name in EDU_FIELDS
                 if _scalar(item.get(name)) and _text(item[name])}
        if entry:
            entries.append(entry)
    return {"education.entries": entries}


# ------------------------------------------------------------------------ qa bank


def new_id() -> str:
    return "jp" + secrets.token_hex(6)


def sanitize_qa_bank(raw: Any) -> list[dict]:
    """String-only, length-capped entries with known types and ids (like the extension)."""
    if not isinstance(raw, list):
        return []
    clean = []
    for entry in raw[:MAX_QA]:
        if not isinstance(entry, dict) or not isinstance(entry.get("label_variants"), list) \
                or not _scalar(entry.get("answer")):
            continue
        labels = [_text(label, 300) for label in entry["label_variants"] if _scalar(label)]
        labels = [label for label in labels if label][:50]
        if not labels:
            continue
        entry_id = entry.get("id")
        clean.append({
            "id": entry_id[:40] if isinstance(entry_id, str) and entry_id else new_id(),
            "label_variants": labels,
            "answer": str(entry["answer"])[:MAX_TEXT],
            "type": entry.get("type") if entry.get("type") in QA_TYPES else "text",
        })
    return clean


def _label_key(label: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*:?.]+$", "", label.strip().lower())).strip()


def merge_qa_bank(existing: list[dict], incoming: list[dict]) -> tuple[list[dict], dict]:
    """Merge incoming entries into existing ones by label_variants overlap.

    Matching entries keep their id, gain new label variants and take the incoming
    answer and type. Unmatched incoming entries are appended. Existing entries are
    never dropped. Returns (merged list, counts).
    """
    merged = [dict(entry, label_variants=list(entry["label_variants"])) for entry in existing]
    counts = {"matched": 0, "added": 0, "answers_changed": 0, "kept": len(existing)}
    for entry in incoming:
        keys = {_label_key(label) for label in entry["label_variants"]}
        target = next((item for item in merged
                       if keys & {_label_key(label) for label in item["label_variants"]}), None)
        if target is None:
            merged.append(dict(entry, label_variants=list(entry["label_variants"])))
            counts["added"] += 1
            continue
        counts["matched"] += 1
        known = {_label_key(label) for label in target["label_variants"]}
        target["label_variants"] += [label for label in entry["label_variants"]
                                     if _label_key(label) not in known][: 50 - len(target["label_variants"])]
        if entry["answer"] and entry["answer"] != target["answer"]:
            target["answer"] = entry["answer"]
            counts["answers_changed"] += 1
        target["type"] = entry.get("type", target.get("type", "text"))
    return merged[:MAX_QA], counts


# ----------------------------------------------------------------------- export


def facts_to_backup(facts: dict[str, Any], qa_bank: list[dict], now: datetime | None = None) -> dict:
    """Build a v2 backup from trusted facts ({key: value}) and a qa_bank list."""
    profile = profile_template()
    for (section, name), key in TEXT_FIELDS.items():
        if key in facts and _scalar(facts[key]):
            profile[section][name] = _text(facts[key])
    for (section, name), key in YES_NO_FIELDS.items():
        if isinstance(facts.get(key), bool):
            profile[section][name] = "Yes" if facts[key] else "No"
    for (section, name), key in LPA_FIELDS.items():
        if _number(facts.get(key)) is not None:
            profile[section][name] = _format_number(_number(facts[key]))
    for (section, name), key in YEARS_FIELDS.items():
        months = _number(facts.get(key))
        if months is not None:
            profile[section][name] = _format_number(round(months / MONTHS_PER_YEAR, 1))
    profile["experience"]["skills"] = ", ".join(_skill_names(facts))
    profile["preferences"]["preferred_locations"] = [
        _text(item, 200) for item in facts.get("preferences.locations") or [] if _scalar(item)]
    profile["education"] = [_education_out(item) for item in facts.get("education.entries") or []
                            if isinstance(item, dict)][:MAX_EDU]
    profile["extra"] = {k: _text(v) for k, v in (facts.get("extension.extra") or {}).items()
                        if EXTRA_KEY_RE.match(str(k)) and k not in FORBIDDEN_KEYS and _scalar(v)}
    cover = facts.get("documents.default_cover_letter")
    profile["default_cover_letter"] = _text(cover, MAX_COVER) if _scalar(cover) else ""
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": stamp.strftime("%Y-%m-%dT%H:%M:%S.") + f"{stamp.microsecond // 1000:03d}Z",
        "profile": profile,
        "qa_bank": sanitize_qa_bank(qa_bank),
    }


def _format_number(value: float | int) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def _skill_names(facts: dict[str, Any]) -> list[str]:
    names = []
    for key, value in sorted(facts.items()):
        if key.startswith("skills.") and isinstance(value, dict) and value.get("name"):
            names.append(str(value["name"]))
        elif key.startswith("skills.") and isinstance(value, str) and value:
            names.append(value)
    return names


def _education_out(item: dict) -> dict[str, str]:
    reverse = {fact: name for name, fact in EDU_TO_FACT.items()}
    out = {name: "" for name in EDU_FIELDS}
    for key, value in item.items():
        name = reverse.get(key, key)
        if name in out and _scalar(value):
            out[name] = _text(value)
    return out
