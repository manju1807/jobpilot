"""A small stdlib validator for the JSON Schema subset used in schemas/*.schema.json.

Supported keywords: type, required, properties, enum, minimum, maximum, items,
additionalProperties. Annotation keywords ($schema, $id, $comment, title,
description, default, examples, format) are accepted and ignored. Any other
keyword raises SchemaError, so a schema can never silently rely on an unenforced rule.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import paths
from .output import ValidationError

VALIDATION_KEYWORDS = frozenset(
    {"type", "required", "properties", "enum", "minimum", "maximum", "items", "additionalProperties"}
)
ANNOTATION_KEYWORDS = frozenset(
    {"$schema", "$id", "$comment", "title", "description", "default", "examples", "format"}
)
SCHEMA_SUFFIX = ".schema.json"

_TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool)
    or (isinstance(v, float) and v.is_integer()),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}


class SchemaError(Exception):
    """The schema itself uses an unsupported keyword or is malformed."""


def schemas_dir() -> Path:
    return paths.plugin_root() / "schemas"


def schema_names() -> list[str]:
    return sorted(p.name[: -len(SCHEMA_SUFFIX)] for p in schemas_dir().glob("*" + SCHEMA_SUFFIX))


def load_schema(name: str) -> dict:
    """Load schemas/<name>.schema.json (name like "agent-envelope")."""
    path = schemas_dir() / f"{name}{SCHEMA_SUFFIX}"
    if not path.is_file():
        raise SchemaError(f"unknown schema: {name}")
    return json.loads(path.read_text(encoding="utf-8"))


def validate(instance: Any, schema: dict, path: str = "$") -> list[str]:
    """Return a list of error strings (empty when the instance is valid)."""
    if not isinstance(schema, dict):
        raise SchemaError(f"schema at {path} must be an object")
    unknown = set(schema) - VALIDATION_KEYWORDS - ANNOTATION_KEYWORDS
    if unknown:
        raise SchemaError(f"unsupported schema keyword(s) at {path}: {', '.join(sorted(unknown))}")
    errors = _check_type(instance, schema, path)
    if errors:
        return errors
    errors += _check_enum(instance, schema, path)
    errors += _check_range(instance, schema, path)
    if isinstance(instance, dict):
        errors += _check_object(instance, schema, path)
    if isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            errors += validate(item, schema["items"], f"{path}[{index}]")
    return errors


def _check_type(instance: Any, schema: dict, path: str) -> list[str]:
    expected = schema.get("type")
    if expected is None:
        return []
    names = expected if isinstance(expected, list) else [expected]
    for name in names:
        if name not in _TYPE_CHECKS:
            raise SchemaError(f"unsupported type {name!r} at {path}")
    if any(_TYPE_CHECKS[name](instance) for name in names):
        return []
    return [f"{path}: expected {' or '.join(names)}, got {_type_name(instance)}"]


def _type_name(value: Any) -> str:
    for name in ("null", "boolean", "integer", "number", "string", "array", "object"):
        if _TYPE_CHECKS[name](value):
            return name
    return type(value).__name__


def _check_enum(instance: Any, schema: dict, path: str) -> list[str]:
    if "enum" not in schema:
        return []
    for option in schema["enum"]:
        if instance == option and isinstance(instance, bool) == isinstance(option, bool):
            return []
    allowed = ", ".join(json.dumps(option) for option in schema["enum"])
    return [f"{path}: {json.dumps(instance)} is not one of {allowed}"]


def _check_range(instance: Any, schema: dict, path: str) -> list[str]:
    if not _TYPE_CHECKS["number"](instance):
        return []
    errors = []
    if "minimum" in schema and instance < schema["minimum"]:
        errors.append(f"{path}: {instance} is less than the minimum {schema['minimum']}")
    if "maximum" in schema and instance > schema["maximum"]:
        errors.append(f"{path}: {instance} is greater than the maximum {schema['maximum']}")
    return errors


def _check_object(instance: dict, schema: dict, path: str) -> list[str]:
    errors = []
    for key in schema.get("required", []):
        if key not in instance:
            errors.append(f"{path}: missing required property {key!r}")
    properties = schema.get("properties", {})
    extra = schema.get("additionalProperties", True)
    for key, value in instance.items():
        child = f"{path}.{key}"
        if key in properties:
            errors += validate(value, properties[key], child)
        elif extra is False:
            errors.append(f"{path}: unexpected property {key!r}")
        elif isinstance(extra, dict):
            errors += validate(value, extra, child)
    return errors


def check_schema(schema: dict, path: str = "$") -> None:
    """Walk a whole schema and raise SchemaError on unsupported keywords or types."""
    if not isinstance(schema, dict):
        raise SchemaError(f"schema at {path} must be an object")
    unknown = set(schema) - VALIDATION_KEYWORDS - ANNOTATION_KEYWORDS
    if unknown:
        raise SchemaError(f"unsupported schema keyword(s) at {path}: {', '.join(sorted(unknown))}")
    types = schema.get("type", [])
    for name in types if isinstance(types, list) else [types]:
        if name not in _TYPE_CHECKS:
            raise SchemaError(f"unsupported type {name!r} at {path}")
    for key, child in schema.get("properties", {}).items():
        check_schema(child, f"{path}.properties.{key}")
    if "items" in schema:
        check_schema(schema["items"], f"{path}.items")
    extra = schema.get("additionalProperties")
    if isinstance(extra, dict):
        check_schema(extra, f"{path}.additionalProperties")


def validate_named(instance: Any, name: str) -> list[str]:
    """Validate against schemas/<name>.schema.json; return error strings."""
    return validate(instance, load_schema(name))


def assert_valid(instance: Any, name: str) -> None:
    """Raise ValidationError (exit 2) listing every problem, if any."""
    errors = validate_named(instance, name)
    if errors:
        raise ValidationError(f"{name} is invalid: " + "; ".join(errors), data={"errors": errors})
