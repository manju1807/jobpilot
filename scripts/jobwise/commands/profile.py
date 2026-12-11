"""`profile` group: candidate facts with provenance (architecture.md sections 1, 8, 11).

Verbs: show, set-fact, confirm, import-resume, import-extension, export-extension, audit.
Every write is logged to audit_events.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import audit, backup, db, paths, schema
from ..cli import group_parser
from ..fsutil import write_json_atomic
from ..io_utils import require_file
from ..output import Result, UsageError, ValidationError
from ..profile import checklist, extension_backup, extract, resumes, store
from ..profile import text as doc_text

QA_BANK_KEY = "extension.qa_bank"
# A backup file can come from anywhere, so its facts are usable for scoring but not
# protected until the user has seen them and passes --confirm.
EXTENSION_PROVENANCE = "resume_extracted"
CONFIRMED_PROVENANCE = "user_confirmed"
MAX_LISTED_VALUE_CHARS = 80


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "profile", "candidate facts with provenance")
    show = verbs.add_parser("show", help="list every fact with its provenance")
    show.set_defaults(func=cmd_show)
    set_fact = verbs.add_parser("set-fact", help="set one fact (value parsed as JSON when possible)")
    set_fact.add_argument("key")
    set_fact.add_argument("value")
    set_fact.add_argument("--provenance", required=True, choices=store.PROVENANCES)
    set_fact.add_argument("--source", help="file, url or note the fact came from")
    set_fact.set_defaults(func=cmd_set_fact)
    confirm = verbs.add_parser("confirm", help="mark facts as user_confirmed")
    confirm.add_argument("key", nargs="+")
    confirm.set_defaults(func=cmd_confirm)
    imp = verbs.add_parser("import-resume", help="extract facts from a resume and register it")
    imp.add_argument("path")
    imp.set_defaults(func=cmd_import_resume)
    ext = verbs.add_parser("import-extension", help="import an autofill extension v2 backup")
    ext.add_argument("backup")
    ext.add_argument("--confirm", action="store_true",
                     help="mark the imported facts user_confirmed (only after the user has reviewed "
                          "the list a plain import prints)")
    ext.set_defaults(func=cmd_import_extension)
    out = verbs.add_parser("export-extension", help="write an autofill extension v2 backup")
    out.add_argument("--out", help="output file (default: <workspace>/profile/extension-backup-<ts>.json)")
    out.set_defaults(func=cmd_export_extension)
    aud = verbs.add_parser("audit", help="missing, conflicting and stale facts; ai_inferred count")
    aud.set_defaults(func=cmd_audit)


def parse_value(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _render_facts(facts: list[dict]) -> str:
    if not facts:
        return "No facts yet: run 'profile import-resume <path>' first."
    width = max(len(fact["key"]) for fact in facts)
    lines = []
    for fact in facts:
        value = fact["value"] if isinstance(fact["value"], str) else json.dumps(fact["value"], ensure_ascii=False)
        value = value if len(value) <= 100 else value[:97] + "..."
        lines.append(f"{fact['key']:<{width}}  {value}  [{fact['provenance']}]")
    return "\n".join(lines)


def cmd_show(args) -> Result:
    conn = db.connect()
    try:
        facts = store.all_facts(conn)
    finally:
        conn.close()
    document = {"version": 1, "facts": [
        {key: fact[key] for key in ("key", "value", "provenance", "source", "created_at", "updated_at")}
        for fact in facts]}
    problems = schema.validate_named(document, "candidate-profile")
    if problems:
        raise ValidationError("stored facts do not match the profile schema", data={"problems": problems})
    return Result(data=document, text=_render_facts(facts))


def cmd_set_fact(args) -> Result:
    store.check_key(args.key)
    value = parse_value(args.value)
    conn = db.connect()
    try:
        old = store.get_fact(conn, args.key)
        change = store.set_fact(conn, args.key, value, args.provenance, args.source)
        if change != "unchanged":
            audit.log("profile.set-fact", args.key, conn=conn, details={
                "change": change, "provenance": args.provenance, "source": args.source,
                "old_provenance": old["provenance"] if old else None})
        conn.commit()
    finally:
        conn.close()
    data = {"key": args.key, "value": value, "provenance": args.provenance, "change": change}
    return Result(data=data, text=f"{args.key} {change} [{args.provenance}]")


def cmd_confirm(args) -> Result:
    for key in args.key:
        store.check_key(key)
    conn = db.connect()
    try:
        changed = store.confirm(conn, args.key)
        flipped = [item for item in changed if item["from"] != "user_confirmed"]
        if flipped:
            audit.log("profile.confirm", ",".join(i["key"] for i in flipped), approval="user", conn=conn,
                      details={"facts": flipped})
        conn.commit()
    finally:
        conn.close()
    text = "\n".join(f"{item['key']}: {item['from']} -> user_confirmed" for item in changed)
    return Result(data={"confirmed": changed}, text=text)


def _report_text(title: str, report: dict) -> str:
    lines = [title]
    for name in ("created", "updated", "unchanged"):
        lines.append(f"  {name}: {len(report[name])}")
    if report["conflicts"]:
        lines.append(f"  conflicts kept as stored ({len(report['conflicts'])}):")
        lines += [f"    {c['key']}: kept {c['kept']!r} [{c['kept_provenance']}], incoming {c['incoming']!r}"
                  for c in report["conflicts"]]
    return "\n".join(lines)


def cmd_import_resume(args) -> Result:
    doc_text.check_path(args.path)
    doc_text.require_reader(args.path)
    document = doc_text.read_document(args.path)
    facts = extract.extract_facts(document.text)
    backup.before_bulk_change("profile-import-resume")
    conn = db.connect()
    try:
        row, created = resumes.register(conn, args.path, kind="original")
        report = store.merge_facts(conn, facts, "resume_extracted", row["path"])
        audit.log("profile.import-resume", row["path"], conn=conn, details={
            "resume_id": row["id"], "registered": created,
            **{name: len(items) for name, items in report.items()}})
        conn.commit()
    finally:
        conn.close()
    warnings = list(document.warnings)
    if len(document.text.strip()) < 300:
        warnings.append("very little text was extracted; check the file with 'resume ats-preview'")
    data = {"resume": row, "registered": created, "facts_found": len(facts), **report, "warnings": warnings}
    text = _report_text(f"Imported {len(facts)} facts from {Path(row['path']).name} (resume id {row['id']})",
                        report)
    return Result(data=data, text=text + "".join(f"\nwarning: {w}" for w in warnings))


def _load_backup(path: str) -> Any:
    target = require_file(path, "backup")
    if target.stat().st_size > extension_backup.MAX_IMPORT_BYTES:
        raise ValidationError("backup file is larger than 1 MB")
    try:
        return json.loads(target.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValidationError(f"backup is not valid JSON: {exc}") from exc


def _short(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= MAX_LISTED_VALUE_CHARS else text[: MAX_LISTED_VALUE_CHARS - 3] + "..."


def _store_extension(conn, facts: dict, incoming_qa: list, provenance: str, source: str) -> tuple:
    facts = {key: value for key, value in facts.items()
             if not (key.startswith("skills.") and store.get_fact(conn, key))}
    report = store.merge_facts(conn, facts, provenance, source)
    if provenance == CONFIRMED_PROVENANCE:  # the user reviewed these values: upgrade same-value facts
        same = [key for key in report["unchanged"] if store.get_fact(conn, key)["provenance"] != provenance]
        report["confirmed"] = [item["key"] for item in store.confirm(conn, same)]
    existing = store.get_fact(conn, QA_BANK_KEY)
    current = extension_backup.sanitize_qa_bank(existing["value"] if existing else [])
    merged, qa_counts = extension_backup.merge_qa_bank(current, incoming_qa)
    store.set_fact(conn, QA_BANK_KEY, merged, provenance, source)
    return facts, report, merged, qa_counts


def cmd_import_extension(args) -> Result:
    data = _load_backup(args.backup)
    facts, incoming_qa = extension_backup.backup_to_facts(data)
    source = f"extension:{Path(args.backup).name}"
    provenance = CONFIRMED_PROVENANCE if args.confirm else EXTENSION_PROVENANCE
    backup.before_bulk_change("profile-import-extension")
    conn = db.connect()
    try:
        facts, report, merged, qa_counts = _store_extension(conn, facts, incoming_qa, provenance, source)
        audit.log("profile.import-extension", source, approval="user" if args.confirm else "n/a", conn=conn,
                  details={**{name: len(items) for name, items in report.items()}, "qa_bank": qa_counts,
                           "provenance": provenance})
        conn.commit()
    finally:
        conn.close()
    listed = [{"key": key, "value": value} for key, value in sorted(facts.items())]
    text = _report_text(f"Imported {len(facts)} facts from the extension backup as {provenance}", report)
    text += (f"\n  qa_bank: {qa_counts['matched']} matched, {qa_counts['added']} added, "
             f"{qa_counts['kept']} kept, {len(merged)} total")
    text += "\nFacts in the backup:\n" + "\n".join(f"  {item['key']}: {_short(item['value'])}" for item in listed)
    if not args.confirm:
        text += ("\nReview these values with the user. If they are right, run the import again with "
                 "--confirm to mark them user_confirmed.")
    result = {**report, "facts_found": len(facts), "provenance": provenance, "facts": listed,
              "qa_bank": {**qa_counts, "total": len(merged)}}
    return Result(data=result, text=text)


def _default_export_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return paths.workspace_dir() / "profile" / f"extension-backup-{stamp}.json"


def cmd_export_extension(args) -> Result:
    target = Path(args.out).expanduser() if args.out else _default_export_path()
    if target.exists() and target.is_dir():
        raise UsageError(f"--out must be a file path, not a folder: {target}")
    conn = db.connect()
    try:
        trusted = store.all_facts(conn, trusted_only=True)
        excluded = [f["key"] for f in store.all_facts(conn) if f["provenance"] not in store.TRUSTED]
        facts = store.facts_dict(trusted)
        backup = extension_backup.facts_to_backup(facts, facts.get(QA_BANK_KEY) or [])
        problems = extension_backup.validate_backup(backup)
        if problems:
            raise ValidationError("export would not pass the extension's import check",
                                  data={"problems": problems})
        write_json_atomic(target, backup)
        audit.log("profile.export-extension", str(target), conn=conn,
                  details={"facts": len(trusted), "excluded_untrusted": len(excluded)})
        conn.commit()
    finally:
        conn.close()
    data = {"out": str(target.resolve()), "facts_used": len(trusted), "excluded_untrusted": excluded,
            "qa_bank": len(backup["qa_bank"])}
    return Result(data=data, text=f"Wrote extension backup to {target} ({len(trusted)} trusted facts; "
                                  f"{len(excluded)} ai_inferred/unknown facts left out)")


def _resume_text(row: dict | None) -> tuple[str | None, str | None]:
    if row is None or not Path(row["path"]).is_file():
        return None, None if row is None else f"registered resume file is missing: {row['path']}"
    doc_text.require_reader(row["path"])
    return doc_text.read_document(row["path"]).text, None


def cmd_audit(args) -> Result:
    conn = db.connect()
    try:
        rows = store.all_facts(conn)
        latest = resumes.latest_original(conn)
    finally:
        conn.close()
    text, warning = _resume_text(latest)
    report = checklist.audit(rows, resume_text=text, region=paths.load_config().get("region", "global"))
    report["resume"] = {"id": latest["id"], "path": latest["path"]} if latest else None
    report["warnings"] = [warning] if warning else []
    return Result(data=report, text=_audit_text(report))


def _audit_text(report: dict) -> str:
    lines = [f"{report['facts_total']} facts; ai_inferred: {report['ai_inferred']['count']}"]
    lines.append(f"Missing ({len(report['missing'])}):")
    lines += [f"  - {item['need']} [{item['items']}]: {item['why']}" for item in report["missing"]]
    lines.append(f"Conflicts ({len(report['conflicts'])}):")
    lines += [f"  - {c['key']}: " + (c.get("detail") or f"stored {c['stored']!r}, resume says {c['resume']!r}")
              for c in report["conflicts"]]
    lines.append(f"Stale ({len(report['stale'])}):")
    lines += [f"  - {s['key']}: {s['detail']}" for s in report["stale"]]
    lines += [f"warning: {w}" for w in report["warnings"]]
    return "\n".join(lines)
