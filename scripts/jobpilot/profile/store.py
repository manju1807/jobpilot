"""candidate_facts persistence with provenance rules.

Provenance (architecture.md section 1): `user_confirmed`, `resume_extracted`,
`source_verified`, `ai_inferred`, `unknown`. Only the first three are usable for
tailoring, screening answers and the extension export.

Merge policy for imports (`merge_facts`): a value from an import never overwrites a
`user_confirmed` or `source_verified` fact with a different value; that difference is
reported as a conflict instead. Weaker facts are updated in place.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Iterable

from .. import db
from ..output import ValidationError

PROVENANCES = ("user_confirmed", "resume_extracted", "source_verified", "ai_inferred", "unknown")
TRUSTED = ("user_confirmed", "resume_extracted", "source_verified")
PROTECTED = ("user_confirmed", "source_verified")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9][a-z0-9_\-]*)+$")
MAX_KEY_LENGTH = 120


def check_key(key: str) -> str:
    if len(key or "") > MAX_KEY_LENGTH or not KEY_RE.match(key or ""):
        raise ValidationError(
            f"invalid fact key {key!r}: use dotted lowercase keys such as skills.react or contact.email"
        )
    return key


def check_provenance(provenance: str) -> str:
    if provenance not in PROVENANCES:
        raise ValidationError(f"invalid provenance {provenance!r}: use one of {', '.join(PROVENANCES)}")
    return provenance


def _row_to_fact(row: dict) -> dict:
    return {
        "key": row["key"],
        "value": db.loads(row["value_json"]),
        "provenance": row["provenance"],
        "source": row["source"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def all_facts(conn: sqlite3.Connection, *, trusted_only: bool = False) -> list[dict]:
    rows = db.query("SELECT * FROM candidate_facts ORDER BY key", conn=conn)
    facts = [_row_to_fact(row) for row in rows]
    return [fact for fact in facts if fact["provenance"] in TRUSTED] if trusted_only else facts


def get_fact(conn: sqlite3.Connection, key: str) -> dict | None:
    rows = db.query("SELECT * FROM candidate_facts WHERE key = ?", (key,), conn=conn)
    return _row_to_fact(rows[0]) if rows else None


def _encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def set_fact(conn: sqlite3.Connection, key: str, value: Any, provenance: str,
             source: str | None = None) -> str:
    """Insert or replace one fact unconditionally; return 'created', 'updated' or 'unchanged'."""
    check_key(key)
    check_provenance(provenance)
    existing = get_fact(conn, key)
    values = {"value_json": _encode(value), "provenance": provenance, "source": source}
    if existing is None:
        db.insert("candidate_facts", {"key": key, **values}, conn=conn)
        return "created"
    same = _encode(existing["value"]) == values["value_json"]
    if same and existing["provenance"] == provenance and existing["source"] == source:
        return "unchanged"
    row_id = db.query("SELECT id FROM candidate_facts WHERE key = ?", (key,), conn=conn)[0]["id"]
    db.update("candidate_facts", row_id, values, conn=conn)
    return "updated"


def merge_facts(conn: sqlite3.Connection, facts: dict[str, Any], provenance: str,
                source: str | None) -> dict[str, list]:
    """Import many facts with the protection policy; return a change report.

    * same value as a trusted fact: unchanged (provenance is never silently upgraded);
    * same value as an untrusted fact: provenance and source are updated;
    * different value from a protected fact of another provenance: kept, reported as a conflict;
    * otherwise the incoming value is written.
    """
    report: dict[str, list] = {"created": [], "updated": [], "unchanged": [], "conflicts": []}
    for key, value in facts.items():
        existing = get_fact(conn, key)
        if existing and _encode(existing["value"]) == _encode(value) and existing["provenance"] in TRUSTED:
            report["unchanged"].append(key)
            continue
        if existing and existing["provenance"] in PROTECTED and existing["provenance"] != provenance:
            report["conflicts"].append({
                "key": key, "kept": existing["value"], "kept_provenance": existing["provenance"],
                "incoming": value, "incoming_source": source,
            })
            continue
        report[set_fact(conn, key, value, provenance, source)].append(key)
    return report


def confirm(conn: sqlite3.Connection, keys: Iterable[str]) -> list[dict]:
    """Flip facts to user_confirmed; raise ValidationError for unknown keys."""
    keys = list(keys)
    missing = [key for key in keys if get_fact(conn, key) is None]
    if missing:
        raise ValidationError(f"no such fact: {', '.join(missing)}", data={"missing": missing})
    changed = []
    for key in keys:
        fact = get_fact(conn, key)
        if fact["provenance"] != "user_confirmed":
            set_fact(conn, key, fact["value"], "user_confirmed", fact["source"])
        changed.append({"key": key, "from": fact["provenance"], "to": "user_confirmed"})
    return changed


def facts_dict(facts: list[dict]) -> dict[str, Any]:
    return {fact["key"]: fact["value"] for fact in facts}


def facts_corpus(facts: list[dict]) -> str:
    """All fact keys and values as one searchable text (for tailor-check)."""
    parts = []
    for fact in facts:
        parts.append(fact["key"])
        parts.append(_flatten(fact["value"]))
    return "\n".join(parts)


def _flatten(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(_flatten(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten(item) for item in value)
    return "" if value is None else str(value)
