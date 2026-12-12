"""schema.py validator and schemas/*.schema.json."""

from __future__ import annotations

import pytest

from jobwise import schema
from jobwise.output import ValidationError

EXPECTED_SCHEMAS = {
    "agent-envelope", "application", "assessment", "audit-event", "candidate-profile", "contact", "job",
    "resume-data",
}

VALID_SAMPLES = {
    "resume-data": {"version": 1, "header": {"name": "Alex Morgan"},
                    "experience": [{"organisation": "Example Co", "role": "Engineer", "bullets": ["Built **3** tools."]}]},
    "agent-envelope": {
        "agent": "job-fit-analyst",
        "status": "ok",
        "findings": ["Strong React match"],
        "evidence": [{"claim": "4 years React", "source": "db:candidate_facts/3", "quote": "React (4 yrs)"}],
        "confidence": 0.8,
        "risks": [],
        "recommendation": "Apply",
        "next_action": "Ask the user to approve",
        "proposed_writes": [{"command": "app add --job 12 --channel naukri", "reason": "fit 4.2"}],
    },
    "candidate-profile": {
        "version": 1,
        "facts": [
            {"key": "contact.email", "value": "asha@example.com", "provenance": "user_confirmed", "source": None},
            {"key": "skills.react", "value": {"years": 4}, "provenance": "resume_extracted"},
        ],
    },
    "job": {"source": "manual", "title": "Frontend Engineer", "company": "Example Labs", "remote": 1,
            "status": "new", "exp_min": 3, "exp_max": None},
    "assessment": {"job_id": 1, "fit_score": 72.5, "fit_band": 3.9, "confidence": 0.6,
                   "matched": [], "missing": ["graphql"], "scam_risk": None, "scam_reasons": []},
    "application": {"job_id": 1, "status": "applied", "channel": "naukri", "override_reason": None},
    "contact": {"name": "Asha Rao", "company": "Example Labs", "profile_url": "https://example.com/asha"},
    "audit-event": {"ts": "2026-01-01T00:00:00Z", "actor": "user", "action": "init", "approval": "n/a",
                    "target": None, "details": None},
}

INVALID_SAMPLES = {
    "resume-data": {"version": 2, "header": {"name": "Alex Morgan"}},
    "agent-envelope": {**VALID_SAMPLES["agent-envelope"], "confidence": 1.5},
    "candidate-profile": {"version": 1, "facts": [{"key": "a", "value": 1, "provenance": "guess"}]},
    "job": {"source": "manual", "title": "x", "status": "open"},
    "assessment": {"job_id": 1, "fit_score": 120, "fit_band": 3, "confidence": 0.5},
    "application": {"job_id": 1, "status": "applied", "channel": "carrier-pigeon"},
    "contact": {"company": "Example Labs"},
    "audit-event": {"ts": "t", "actor": "user", "action": "x", "approval": "maybe"},
}


def test_all_schemas_present():
    assert set(schema.schema_names()) == EXPECTED_SCHEMAS


@pytest.mark.parametrize("name", sorted(EXPECTED_SCHEMAS))
def test_schema_uses_supported_subset(name):
    loaded = schema.load_schema(name)
    assert loaded["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    schema.check_schema(loaded)


@pytest.mark.parametrize("name", sorted(EXPECTED_SCHEMAS))
def test_valid_sample(name):
    assert schema.validate_named(VALID_SAMPLES[name], name) == []


@pytest.mark.parametrize("name", sorted(EXPECTED_SCHEMAS))
def test_invalid_sample(name):
    assert schema.validate_named(INVALID_SAMPLES[name], name)


def test_envelope_requires_every_field():
    sample = dict(VALID_SAMPLES["agent-envelope"])
    del sample["proposed_writes"]
    errors = schema.validate_named(sample, "agent-envelope")
    assert errors == ["$: missing required property 'proposed_writes'"]


def test_type_checks():
    assert schema.validate(3, {"type": "integer"}) == []
    assert schema.validate(3.0, {"type": "integer"}) == []
    assert schema.validate(True, {"type": "integer"}) == ["$: expected integer, got boolean"]
    assert schema.validate(True, {"type": "number"})
    assert schema.validate(None, {"type": ["string", "null"]}) == []
    assert schema.validate(1, {"type": ["string", "null"]}) == ["$: expected string or null, got integer"]
    assert schema.validate([], {"type": "object"}) == ["$: expected object, got array"]


def test_enum_distinguishes_booleans_from_numbers():
    assert schema.validate(1, {"enum": [True]})
    assert schema.validate(True, {"enum": [True]}) == []
    assert schema.validate(None, {"enum": ["a", None]}) == []


def test_minimum_maximum():
    rule = {"type": "number", "minimum": 0, "maximum": 1}
    assert schema.validate(0, rule) == [] and schema.validate(1, rule) == []
    assert schema.validate(-0.1, rule) == ["$: -0.1 is less than the minimum 0"]
    assert schema.validate(1.1, rule) == ["$: 1.1 is greater than the maximum 1"]


def test_nested_paths_and_items():
    rule = {"type": "object", "properties": {"list": {"type": "array", "items": {"type": "string"}}}}
    assert schema.validate({"list": ["a", 2]}, rule) == ["$.list[1]: expected string, got integer"]


def test_additional_properties():
    closed = {"type": "object", "properties": {"a": {}}, "additionalProperties": False}
    assert schema.validate({"a": 1, "b": 2}, closed) == ["$: unexpected property 'b'"]
    typed = {"type": "object", "additionalProperties": {"type": "integer"}}
    assert schema.validate({"x": 1}, typed) == []
    assert schema.validate({"x": "1"}, typed) == ["$.x: expected integer, got string"]
    assert schema.validate({"x": "anything"}, {"type": "object"}) == []


def test_unsupported_keyword_raises():
    with pytest.raises(schema.SchemaError):
        schema.validate("a", {"pattern": "^a$"})
    with pytest.raises(schema.SchemaError):
        schema.check_schema({"properties": {"a": {"minLength": 1}}})
    with pytest.raises(schema.SchemaError):
        schema.validate("a", {"type": "text"})
    with pytest.raises(schema.SchemaError):
        schema.load_schema("does-not-exist")


def test_assert_valid_raises_exit_code_2():
    with pytest.raises(ValidationError) as info:
        schema.assert_valid(INVALID_SAMPLES["job"], "job")
    assert info.value.exit_code == 2
    assert info.value.data["errors"]
    schema.assert_valid(VALID_SAMPLES["job"], "job")
