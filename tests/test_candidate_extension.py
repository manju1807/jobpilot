"""profile/extension_backup.py: facts <-> autofill extension v2 backup."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from jobpilot.output import ValidationError
from jobpilot.profile import extension_backup as eb

FIXTURE = Path(__file__).parent / "fixtures" / "extension_backup_v2.json"


def _backup() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_import_maps_inner_fields_to_facts():
    facts, qa = eb.backup_to_facts(_backup())
    assert facts["identity.name"] == "Meera Kulkarni"
    assert facts["contact.phone"] == "9000011111"
    assert facts["location.current_city"] == "Pune"
    assert facts["links.linkedin"] == "https://www.linkedin.com/in/meera-kulkarni-example"
    assert facts["experience.current_title"] == "Software Engineer"
    assert facts["experience.total_months"] == 54
    assert facts["experience.relevant_months"] == 48
    assert facts["notice.period"] == "30"
    assert facts["notice.offer_in_hand"] is False
    assert facts["preferences.locations"] == ["Pune", "Hyderabad"]
    assert facts["education.entries"][0]["field"] == "Computer Science"
    assert len(qa) == 2


def test_compensation_is_stored_in_lpa_numbers():
    facts, _ = eb.backup_to_facts(_backup())
    assert facts["compensation.current_ctc_lpa"] == 12.5
    assert facts["compensation.expected_ctc_lpa"] == 18
    assert facts["compensation.expected_ctc_negotiable"] is True


def test_skills_are_canonicalised_and_deduplicated():
    facts, _ = eb.backup_to_facts(_backup())
    skills = {k: v for k, v in facts.items() if k.startswith("skills.")}
    assert skills["skills.react"] == {"name": "react", "where": "extension"}
    assert "skills.nodejs" in skills
    assert len(skills) == 4  # React and ReactJS collapse to one skill


def test_blank_fields_and_forbidden_extra_keys_are_dropped():
    facts, _ = eb.backup_to_facts(_backup())
    assert "personal.date_of_birth" not in facts
    assert "preferences.travel_ok" not in facts
    assert facts["extension.extra"] == {"standing_backlogs": "0"}


def test_backup_without_format_header_is_accepted():
    data = _backup()
    data.pop("format")
    data.pop("version")
    facts, _ = eb.backup_to_facts(data)
    assert facts["contact.email"] == "meera.kulkarni@example.com"


@pytest.mark.parametrize("mutate,message", [
    (lambda d: d.update(format="other"), "format"),
    (lambda d: d.update(version=1), "version"),
    (lambda d: d.pop("profile"), "profile"),
    (lambda d: d.update(qa_bank={}), "qa_bank"),
    (lambda d: d.update(qa_bank=[{"label_variants": "x", "answer": "y"}]), "label_variants"),
    (lambda d: d.update(qa_bank=[{"label_variants": ["x"], "answer": 3}]), "label_variants"),
])
def test_invalid_backups_are_rejected(mutate, message):
    data = _backup()
    mutate(data)
    with pytest.raises(ValidationError, match=message):
        eb.backup_to_facts(data)


def test_non_object_is_rejected():
    assert eb.validate_backup([]) == ["File is not a JSON object."]


def test_sanitize_qa_bank_assigns_ids_and_types():
    clean = eb.sanitize_qa_bank([
        {"label_variants": ["Notice?", 5, ""], "answer": "30", "type": "weird"},
        {"label_variants": [], "answer": "drop me"},
        "not an entry",
    ])
    assert len(clean) == 1
    assert clean[0]["type"] == "text" and clean[0]["id"].startswith("jp")
    assert clean[0]["label_variants"] == ["Notice?", "5"]


def test_merge_qa_bank_by_label_overlap_never_drops():
    existing = [
        {"id": "a", "label_variants": ["Notice period"], "answer": "30", "type": "text"},
        {"id": "b", "label_variants": ["Relocate?"], "answer": "Yes", "type": "radio"},
    ]
    incoming = [
        {"id": "z", "label_variants": ["notice period:", "Notice (days)"], "answer": "15", "type": "number"},
        {"id": "y", "label_variants": ["Expected CTC"], "answer": "18", "type": "text"},
    ]
    merged, counts = eb.merge_qa_bank(existing, incoming)
    assert [e["id"] for e in merged] == ["a", "b", "y"]
    assert merged[0]["answer"] == "15" and merged[0]["type"] == "number"
    assert merged[0]["label_variants"] == ["Notice period", "Notice (days)"]
    assert counts == {"matched": 1, "added": 1, "answers_changed": 1, "kept": 2}
    assert existing[0]["answer"] == "30"  # inputs are not mutated


def test_export_passes_extension_validation_and_round_trips():
    facts, qa = eb.backup_to_facts(_backup())
    now = datetime(2026, 12, 1, 9, 30, 15, 123000, tzinfo=timezone.utc)
    backup = eb.facts_to_backup(facts, qa, now=now)
    assert eb.validate_backup(backup) == []
    assert backup["format"] == "job-autofill-india" and backup["version"] == 2
    assert backup["exported_at"] == "2026-12-01T09:30:15.123Z"
    assert backup["profile"]["compensation"]["current_ctc_lpa"] == "12.5"
    assert backup["profile"]["experience"]["total_experience_years"] == "4.5"
    assert backup["profile"]["notice"]["offer_in_hand"] == "No"
    assert backup["profile"]["education"][0]["specialization"] == "Computer Science"
    again, qa_again = eb.backup_to_facts(backup)
    assert again == facts
    assert qa_again == qa


def test_export_profile_has_every_extension_field():
    profile = eb.facts_to_backup({}, [])["profile"]
    assert set(profile) == {"personal", "contact", "experience", "education", "compensation", "notice",
                            "preferences", "screening", "default_cover_letter", "extra"}
    assert all(isinstance(v, str) for v in profile["contact"].values())
    assert profile["preferences"]["preferred_locations"] == []
