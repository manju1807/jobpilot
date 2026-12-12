"""`job` command group (package B): add, import, feed, list, show, assess, scam, triage, dedup, note.

Fetched job text is untrusted data (references/safety.md): it is parsed and stored,
never followed. `show` returns the JD wrapped in untrusted-content markers.
"""

from __future__ import annotations

import re
import sqlite3
import urllib.parse
from pathlib import Path

from .. import audit, backup, db, paths
from ..cli import group_parser
from ..io_utils import read_text_arg
from ..jobs import bulk, dedup, feeds, intake, parse, resume_source
from ..output import CliError, Result, UsageError, ValidationError
from ..scoring import jobfit, scam

STATUSES = ("new", "shortlisted", "skipped", "applied", "closed")
NOTE_KINDS = ("note", "research")
DEFAULT_FEED_LIMIT = 25
DEFAULT_LIST_LIMIT = 100
DEFAULT_TRIAGE_LIMIT = 50
OPEN_STATUSES = ("new", "shortlisted")
MAX_LIMIT = 1000
BAND_MAX = 5.0
ASSESSED_BY = "jobwise:jobfit-v1"
HOST_SOURCES = {"naukri.com": "naukri", "linkedin.com": "linkedin", "greenhouse.io": "greenhouse",
                "lever.co": "lever", "ashbyhq.com": "ashby", "myworkdayjobs.com": "workday"}
IMPORT_SOURCES = frozenset({*HOST_SOURCES.values(), "manual", "company_site", "referral", "email"})
MAX_FIELD_CHARS = 200
MULTILINE_FIELDS = ("jd_text",)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")
LIST_COLUMNS = ("id", "company", "title", "location", "remote", "status", "source", "posted_at",
                "last_seen", "fit_score", "fit_band", "scam_risk")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "job", "add, discover, score and research jobs")
    _register_add(verbs)
    _register_import(verbs)
    feed = verbs.add_parser("feed", help="import jobs from a public Greenhouse, Lever or Ashby board")
    feed.add_argument("kind", choices=feeds.FEEDS)
    feed.add_argument("board", help="board token / company slug, e.g. acmeco")
    feed.add_argument("--filter", dest="keyword", help="keep jobs whose title or location has a keyword (comma = any)")
    feed.add_argument("--limit", type=int, default=DEFAULT_FEED_LIMIT, help=f"most jobs to save (default {DEFAULT_FEED_LIMIT})")
    feed.add_argument("--company", help="company name to record (default: the board name)")
    feed.add_argument("--dry-run", action="store_true", help="show what would be saved")
    feed.set_defaults(func=cmd_feed)
    _register_list(verbs)
    show = verbs.add_parser("show", help="show one job with its latest assessment and notes")
    show.add_argument("id", type=int)
    show.set_defaults(func=cmd_show)
    for name, func, text in (("assess", cmd_assess, "job-fit score against the latest original resume"),
                             ("scam", cmd_scam, "rule-based scam signals and risk level")):
        verb = verbs.add_parser(name, help=text)
        verb.add_argument("id", type=int)
        verb.add_argument("--dry-run", action="store_true", help="compute without saving")
        verb.set_defaults(func=func)
    triage = verbs.add_parser("triage", help="scam-check and fit-score open jobs in one run, ranked")
    triage.add_argument("--all", dest="rescore", action="store_true",
                        help="re-check open jobs that already have results (default: only unchecked ones)")
    triage.add_argument("--limit", type=int, default=DEFAULT_TRIAGE_LIMIT,
                        help=f"most jobs to check, newest first (default {DEFAULT_TRIAGE_LIMIT})")
    triage.add_argument("--dry-run", action="store_true", help="compute without saving")
    triage.set_defaults(func=cmd_triage)
    dup = verbs.add_parser("dedup", help="merge near-duplicate jobs (oldest kept)")
    dup.add_argument("--dry-run", action="store_true", help="report merges without changing anything")
    dup.set_defaults(func=cmd_dedup)
    note = verbs.add_parser("note", help="append a note or company research to a job")
    note.add_argument("id", type=int)
    note.add_argument("--text", required=True, help="note text, or '-' to read stdin")
    note.add_argument("--kind", choices=NOTE_KINDS, default="note")
    note.add_argument("--source", help="url or file the note is based on")
    note.set_defaults(func=cmd_note)


def _register_add(verbs) -> None:
    add = verbs.add_parser("add", help="add a job from pasted text (file or '-') or one URL")
    add.add_argument("--text", metavar="FILE|-", help="JD text file, or '-' for stdin")
    add.add_argument("--url", help="job page to fetch (only this URL), or the page the pasted text came from")
    add.add_argument("--source", help="naukri, linkedin, greenhouse, lever, ashby, manual, ... (default: guessed)")
    add.add_argument("--source-job-id", dest="source_job_id")
    for flag in ("company", "title", "location", "currency"):
        add.add_argument(f"--{flag}")
    add.add_argument("--remote", choices=("yes", "no"))
    add.add_argument("--exp-min", dest="exp_min", type=float)
    add.add_argument("--exp-max", dest="exp_max", type=float)
    add.add_argument("--salary", help="salary text, e.g. '12-18 LPA' or '$120k-$150k'")
    add.add_argument("--posted", help="posted text, e.g. '3 days ago' or '2026-11-30'")
    add.set_defaults(func=cmd_add)


def _register_import(verbs) -> None:
    imp = verbs.add_parser("import", help="add many jobs from a list of URLs (.txt) or a CSV")
    imp.add_argument("file", help="text file with one job URL per line, or a .csv with a url or jd_file column")
    imp.add_argument("--fetch", action="store_true",
                     help="fetch each URL (one request per row; LinkedIn and Naukri are never fetched)")
    imp.add_argument("--limit", type=int, default=bulk.DEFAULT_IMPORT_LIMIT,
                     help=f"most rows to process (default {bulk.DEFAULT_IMPORT_LIMIT}, max {bulk.MAX_IMPORT_LIMIT})")
    imp.add_argument("--dry-run", action="store_true", help="show the plan without reading, fetching or saving")
    imp.set_defaults(func=cmd_import)


def _register_list(verbs) -> None:
    lst = verbs.add_parser("list", help="list saved jobs with their latest fit and scam results")
    lst.add_argument("--status", choices=STATUSES)
    lst.add_argument("--source")
    lst.add_argument("--min-fit", dest="min_fit", type=float,
                     help="minimum fit band 1-5 (values above 5 are read as a 0-100 fit score)")
    lst.add_argument("--limit", type=int, default=DEFAULT_LIST_LIMIT)
    lst.set_defaults(func=cmd_list)


# ------------------------------------------------------------------------ helpers


def _check_limit(value: int) -> int:
    if value < 1 or value > MAX_LIMIT:
        raise UsageError(f"--limit must be between 1 and {MAX_LIMIT}")
    return value


def load_job(conn: sqlite3.Connection, job_id: int) -> dict:
    job = db.get("jobs", job_id, conn=conn)
    if job is None:
        raise ValidationError(f"job {job_id} not found")
    return job


def latest_assessment(conn: sqlite3.Connection, job_id: int) -> dict | None:
    rows = db.query("SELECT * FROM assessments WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,), conn=conn)
    return rows[0] if rows else None


def decode_assessment(row: dict | None) -> dict | None:
    if row is None:
        return None
    out = {key: value for key, value in row.items() if not key.endswith("_json")}
    for key in ("matched", "missing", "evidence", "scam_reasons"):
        out[key] = db.loads(row.get(f"{key}_json"), [])
    return out


def guess_source(url: str | None) -> str:
    host = (urllib.parse.urlparse(url or "").hostname or "").lower()
    for domain, source in HOST_SOURCES.items():
        if host == domain or host.endswith("." + domain):
            return source
    return "manual"


def _open() -> sqlite3.Connection:
    return db.connect()


def one_line(value, limit: int = MAX_FIELD_CHARS):
    """An externally derived single-line field, safe to print: no newlines or control
    characters, at most ``limit`` characters. Non-text values pass through."""
    if not isinstance(value, str):
        return value
    flat = " ".join(_CONTROL_RE.sub(" ", value).split())
    return flat if len(flat) <= limit else flat[: limit - 3].rstrip() + "..."


def clean_fields(row: dict) -> dict:
    """A copy of a job row with every text field except the JD flattened by `one_line`."""
    return {key: value if key in MULTILINE_FIELDS else one_line(value) for key, value in row.items()}


# ---------------------------------------------------------------------------- add


def _overrides(args) -> dict:
    values = {key: getattr(args, key) for key in ("company", "title", "location", "currency",
                                                  "exp_min", "exp_max", "source_job_id")}
    if args.remote:
        values["remote"] = 1 if args.remote == "yes" else 0
    if args.salary:
        values.update(_salary_override(args.salary, args.currency))
    if args.posted:
        values["posted_text"] = args.posted
        posted = parse.posted_date(args.posted, parse.today_utc())
        values["posted_at"] = posted.isoformat() if posted else None
    return values


def _salary_override(text: str, currency: str | None) -> dict:
    parsed = parse.parse_salary_segment(text) or {}
    return {"salary_text": text, "salary_min": parsed.get("salary_min"),
            "salary_max": parsed.get("salary_max"), "currency": currency or parsed.get("currency")}


def cmd_add(args) -> Result:
    if not args.text and not args.url:
        raise UsageError("give --text FILE|- or --url URL")
    db.connect().close()  # fail fast (exit 4) before reading stdin or fetching
    text = read_text_arg(args.text, "JD text", errors="replace") if args.text else intake.fetch_jd_text(args.url)
    source = args.source or guess_source(args.url)
    values, warnings = intake.build_job(text, source=source, url=args.url, overrides=_overrides(args))
    conn = _open()
    try:
        saved = intake.save_job(conn, values, reopen=True)
        action = "job.add" if saved["created"] else "job.seen"
        audit.log(action, f"jobs/{saved['id']}", details={"source": source, "url": args.url,
                  "jd_changed": saved["jd_changed"], "reopened": saved["reopened"]}, conn=conn)
        conn.commit()
        saved = clean_fields(intake.write_due_snapshot(conn, saved))
    finally:
        conn.close()
    data = {**saved, "fields": clean_fields({k: values[k] for k in intake.JOB_FIELDS}),
            "dedup_key": values["dedup_key"], "warnings": warnings, "fetched": bool(args.url and not args.text)}
    return Result(data=data, text="\n".join([_add_text(saved), *[f"warning: {w}" for w in warnings]]))


def _add_text(saved: dict) -> str:
    verb = "Added" if saved["created"] else "Already saved as"
    text = f"{verb} job {saved['id']}: {saved['title']} at {saved['company'] or 'unknown company'}"
    if saved["jd_changed"]:
        text += " (job description updated)"
    if saved["reopened"]:
        text += " (reopened)"
    return text


# ------------------------------------------------------------------------- import


def cmd_import(args) -> Result:
    if not 1 <= args.limit <= bulk.MAX_IMPORT_LIMIT:
        raise UsageError(f"--limit must be between 1 and {bulk.MAX_IMPORT_LIMIT}")
    db.connect().close()  # fail fast (exit 4) before reading or fetching
    path = Path(args.file).expanduser()
    rows = bulk.read_rows(path)
    planned = bulk.plan_rows(rows[:args.limit], path.parent, fetch=args.fetch)
    base = {"file": str(path), "rows": len(rows), "not_processed": max(0, len(rows) - args.limit)}
    skipped = [_brief(row, "reason") for row in planned if row["action"] == bulk.ACTION_SKIP]
    todo = [row for row in planned if row["action"] != bulk.ACTION_SKIP]
    if args.dry_run:
        data = {**base, "dry_run": True, "plan": [_brief(row, "action") for row in todo], "skipped": skipped}
        return Result(data=data, text=f"{len(todo)} rows would be imported, {len(skipped)} skipped (dry run)")
    built, failed = _build_rows(todo)
    backup_path = backup.before_bulk_change("job-import") if built else None
    added, existing = _save_import(built, path) if built else ([], [])
    data = {**base, "dry_run": False, "added": added, "existing": existing, "skipped": skipped, "failed": failed,
            "backup": backup_path}
    return Result(data=data, text=f"{len(added)} added, {len(existing)} already saved, "
                                  f"{len(skipped)} skipped, {len(failed)} failed")


def _brief(row: dict, extra: str) -> dict:
    keys = ("row", "url", "company", "title", extra)
    return {key: one_line(row[key]) for key in keys if row.get(key) is not None}


def _row_overrides(row: dict) -> dict:
    values = {key: row.get(key) for key in ("company", "title", "location")}
    if row.get("salary"):
        values.update(_salary_override(row["salary"], None))
    if row.get("posted"):
        posted = parse.posted_date(row["posted"], parse.today_utc())
        values.update({"posted_text": row["posted"], "posted_at": posted.isoformat() if posted else None})
    return values


def _import_source(row: dict) -> str:
    """A known source name from the CSV, else one guessed from the URL (the CSV is untrusted)."""
    given = (row.get("source") or "").strip().lower()
    return given if given in IMPORT_SOURCES else guess_source(row.get("url"))


def _build_rows(todo: list[dict]) -> tuple[list[dict], list[dict]]:
    """Read or fetch each row and parse it; a failing row is reported, never fatal."""
    built, failed = [], []
    for row in todo:
        try:
            text = bulk.load_text(row)
            source = _import_source(row)
            values, warnings = intake.build_job(text, source=source, url=row.get("url"),
                                                overrides=_row_overrides(row))
        except CliError as exc:
            failed.append({**_brief(row, "action"), "error": one_line(str(exc))})
            continue
        built.append({"row": row["row"], "values": values, "warnings": [one_line(w) for w in warnings]})
    return built, failed


def _save_import(built: list[dict], path: Path) -> tuple[list[dict], list[dict]]:
    added, existing, saved_all = [], [], []
    conn = _open()
    try:
        for item in built:
            saved = intake.save_job(conn, item["values"], reopen=True)
            saved_all.append(saved)
            entry = {"row": item["row"], "id": saved["id"], "title": one_line(saved["title"]),
                     "company": one_line(saved["company"]), "warnings": item["warnings"]}
            (added if saved["created"] else existing).append(entry)
        audit.log("job.import", path.name, details={"added": [e["id"] for e in added],
                  "existing": [e["id"] for e in existing]}, conn=conn)
        conn.commit()
        for saved in saved_all:
            intake.write_due_snapshot(conn, saved)
    finally:
        conn.close()
    return added, existing


# --------------------------------------------------------------------------- feed


def cmd_feed(args) -> Result:
    limit = _check_limit(args.limit)
    db.connect().close()
    loaded = feeds.load_feed(args.kind, args.board, keyword=args.keyword, limit=limit, company=args.company)
    brief = [clean_fields({"title": job["title"], "location": job["location"], "url": job["url"]})
             for job in loaded["jobs"]]
    if args.dry_run:
        data = {**{k: loaded[k] for k in ("url", "total", "matched")}, "dry_run": True, "jobs": brief}
        return Result(data=data, text=f"{len(brief)} of {loaded['total']} jobs would be saved (dry run)")
    added, existing = _save_feed_jobs(loaded["jobs"], args)
    data = {"url": loaded["url"], "total": loaded["total"], "matched": loaded["matched"],
            "added": added, "existing": existing, "dry_run": False}
    return Result(data=data, text=f"{args.kind}/{args.board}: {len(added)} added, {len(existing)} already saved "
                                  f"({loaded['matched']} matched of {loaded['total']})")


def _save_feed_jobs(jobs: list[dict], args) -> tuple[list[int], list[int]]:
    added, existing, saved_all = [], [], []
    conn = _open()
    try:
        for values in jobs:
            saved = intake.save_job(conn, values)
            saved_all.append(saved)
            (added if saved["created"] else existing).append(saved["id"])
        audit.log("job.feed", f"{args.kind}/{args.board}",
                  details={"added": added, "existing": existing, "filter": args.keyword}, conn=conn)
        conn.commit()
        for saved in saved_all:
            intake.write_due_snapshot(conn, saved)
    finally:
        conn.close()
    return added, existing


# --------------------------------------------------------------------------- list


def _min_fit_clause(min_fit: float | None) -> tuple[str, list]:
    if min_fit is None:
        return "", []
    column = "a.fit_band" if min_fit <= BAND_MAX else "a.fit_score"
    return f" AND {column} >= ?", [min_fit]


def cmd_list(args) -> Result:
    limit = _check_limit(args.limit)
    sql = ("SELECT j.id, j.company, j.title, j.location, j.remote, j.status, j.source, j.posted_at, "
           "j.last_seen, a.fit_score, a.fit_band, a.scam_risk FROM jobs j LEFT JOIN assessments a "
           "ON a.id = (SELECT MAX(id) FROM assessments WHERE job_id = j.id) WHERE 1 = 1")
    params: list = []
    for column, value in (("j.status", args.status), ("j.source", args.source)):
        if value:
            sql += f" AND {column} = ?"
            params.append(value)
    clause, extra = _min_fit_clause(args.min_fit)
    rows = [clean_fields(row) for row in db.query(sql + clause + " ORDER BY j.id DESC LIMIT ?",
                                                    [*params, *extra, limit])]
    return Result(data=rows, text=_list_text(rows))


def _list_text(rows: list[dict]) -> str:
    if not rows:
        return "No jobs match."
    lines = []
    for row in rows:
        fit = f"band {row['fit_band']:g}" if row["fit_band"] is not None else "not assessed"
        scam_risk = f", scam {row['scam_risk']}" if row["scam_risk"] else ""
        lines.append(f"#{row['id']} [{row['status']}] {row['title']} - {row['company'] or '?'} "
                     f"({row['location'] or 'location ?'}) {fit}{scam_risk}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- show


def cmd_show(args) -> Result:
    conn = _open()
    try:
        job = load_job(conn, args.id)
        assessment = decode_assessment(latest_assessment(conn, args.id))
    finally:
        conn.close()
    job = clean_fields(job)
    job["jd_text"] = intake.wrap_untrusted(job.get("jd_text") or "", job.get("url") or job.get("source"))
    notes = intake.read_notes(args.id)
    snapshot = intake.snapshot_path(args.id)
    data = {"job": job, "assessment": assessment,
            "notes": intake.wrap_untrusted(notes, f"jobs/{args.id}.notes.md") if notes else None,
            "snapshot": str(snapshot) if snapshot.exists() else None}
    return Result(data=data)


# ------------------------------------------------------------------------- assess


def load_facts(conn: sqlite3.Connection) -> dict:
    rows = db.query("SELECT key, value_json, provenance, source FROM candidate_facts", conn=conn)
    return {row["key"]: {"value": db.loads(row["value_json"], row["value_json"]),
                         "provenance": row["provenance"], "source": row["source"]} for row in rows}


def _threshold() -> float:
    value = paths.load_config().get("fit_threshold", 4.0)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 4.0


def _save_assessment(conn: sqlite3.Connection, job_id: int, result: dict) -> int:
    previous = latest_assessment(conn, job_id) or {}
    row = {"job_id": job_id, "fit_score": result["fit_score"], "fit_band": result["fit_band"],
           "confidence": result["confidence"], "matched_json": result["matched"],
           "missing_json": result["missing"], "evidence_json": result["evidence"],
           "scam_risk": previous.get("scam_risk"), "scam_reasons_json": previous.get("scam_reasons_json"),
           "assessed_by": ASSESSED_BY}
    assessment_id = db.insert("assessments", row, conn=conn)
    audit.log("job.assess", f"jobs/{job_id}", details={"assessment_id": assessment_id,
              "fit_score": result["fit_score"], "fit_band": result["fit_band"]}, conn=conn)
    return assessment_id


def cmd_assess(args) -> Result:
    conn = _open()
    try:
        job = load_job(conn, args.id)
        resume, resume_text = resume_source.load_latest(conn)
        result = jobfit.assess(job, resume_text, load_facts(conn), resume_id=resume and resume["id"])
        threshold = _threshold()
        assessment_id = None if args.dry_run else _save_assessment(conn, args.id, result)
        conn.commit()
    finally:
        conn.close()
    data = {"job_id": args.id, "assessment_id": assessment_id, "dry_run": bool(args.dry_run),
            "resume_id": resume and resume["id"], "threshold": threshold,
            "passes_threshold": result["fit_band"] >= threshold, **result}
    if resume is None:
        data["warnings"] = ["no original resume found: run 'resume add' first; JD match scored 50"]
    gate = "passes" if data["passes_threshold"] else "is below"
    text = (f"Job {args.id}: fit {result['fit_score']:g}/100, band {result['fit_band']:g}, confidence "
            f"{result['confidence']:.2f}; {gate} the threshold {threshold:g}")
    return Result(data=data, text=text)


# --------------------------------------------------------------------------- scam


def _save_scam(conn: sqlite3.Connection, job_id: int, result: dict) -> tuple[int, bool]:
    latest = latest_assessment(conn, job_id)
    values = {"scam_risk": result["risk"], "scam_reasons_json": result["reasons"]}
    if latest:
        db.update("assessments", latest["id"], values, conn=conn)
        assessment_id, created = latest["id"], False
    else:
        assessment_id = db.insert("assessments", {"job_id": job_id, **values, "assessed_by": "jobwise:scam-v1"}, conn=conn)
        created = True
    audit.log("job.scam", f"jobs/{job_id}", details={"assessment_id": assessment_id, "risk": result["risk"],
              "score": result["score"]}, conn=conn)
    return assessment_id, created


def cmd_scam(args) -> Result:
    conn = _open()
    try:
        job = load_job(conn, args.id)
        result = scam.evaluate(job)
        assessment_id, created = (None, False) if args.dry_run else _save_scam(conn, args.id, result)
        conn.commit()
    finally:
        conn.close()
    data = {"job_id": args.id, "assessment_id": assessment_id, "created_assessment": created,
            "dry_run": bool(args.dry_run), **result}
    lines = [f"Job {args.id}: scam risk {result['risk']} (score {result['score']})"]
    lines += [f"- {reason}" for reason in result["reasons"]]
    return Result(data=data, text="\n".join(lines))


# ------------------------------------------------------------------------- triage


def _triage_jobs(conn: sqlite3.Connection, rescore: bool, limit: int) -> list[dict]:
    jobs = db.query(f"SELECT * FROM jobs WHERE status IN ({','.join('?' * len(OPEN_STATUSES))}) "
                    "ORDER BY id DESC", OPEN_STATUSES, conn=conn)
    if not rescore:
        jobs = [job for job in jobs if not _fully_checked(latest_assessment(conn, job["id"]))]
    return jobs[:limit]


def _fully_checked(assessment: dict | None) -> bool:
    return bool(assessment) and assessment.get("fit_band") is not None and assessment.get("scam_risk") is not None


def _verdict(fit_band: float, risk: str, threshold: float) -> str:
    if risk == "high":
        return "skip: high scam risk"
    if risk == "medium":
        return "check: run scam-check first"
    return "apply" if fit_band >= threshold else "below threshold"


_VERDICT_ORDER = {"apply": 0, "below threshold": 1, "check: run scam-check first": 2, "skip: high scam risk": 3}


def cmd_triage(args) -> Result:
    limit = _check_limit(args.limit)
    conn = _open()
    try:
        resume, resume_text = resume_source.load_latest(conn)
        facts, threshold = load_facts(conn), _threshold()
        rows = []
        for job in _triage_jobs(conn, args.rescore, limit):
            fit = jobfit.assess(job, resume_text, facts, resume_id=resume and resume["id"])
            risk = scam.evaluate(job)
            if not args.dry_run:
                _save_assessment(conn, job["id"], fit)
                _save_scam(conn, job["id"], risk)
            rows.append({"job_id": job["id"], "company": one_line(job["company"]), "title": one_line(job["title"]),
                         "fit_score": fit["fit_score"], "fit_band": fit["fit_band"], "confidence": fit["confidence"],
                         "scam_risk": risk["risk"], "verdict": _verdict(fit["fit_band"], risk["risk"], threshold)})
        conn.commit()
    finally:
        conn.close()
    rows.sort(key=lambda r: (_VERDICT_ORDER[r["verdict"]], -r["fit_band"], -r["job_id"]))
    data = {"threshold": threshold, "dry_run": bool(args.dry_run), "checked": len(rows), "jobs": rows,
            "resume_id": resume and resume["id"]}
    if resume is None:
        data["warnings"] = ["no original resume found: run 'resume add' first; JD match scored 50"]
    lines = [f"{r['job_id']:>4}  band {r['fit_band']:<4g} {r['scam_risk']:<6} {r['verdict']:<28} "
             f"{r['title']} at {r['company'] or 'unknown company'}" for r in rows]
    return Result(data=data, text="\n".join(lines) or "No unchecked open jobs.")


# -------------------------------------------------------------------------- dedup


MERGE_FILL = ("url", "location", "remote", "exp_min", "exp_max", "salary_text", "salary_min",
              "salary_max", "currency", "posted_text", "posted_at", "jd_text", "jd_hash")


def _has_application(conn: sqlite3.Connection, job_id: int) -> bool:
    return bool(db.query("SELECT 1 FROM applications WHERE job_id = ? LIMIT 1", (job_id,), conn=conn))


REPOINT_TABLES = ("outreach", "resumes", "autopilot_items")


def _merge(conn: sqlite3.Connection, keep: dict, dup: dict) -> list[tuple[int, str]]:
    """Merge ``dup`` into ``keep`` in the database; return the notes to write after commit."""
    fill = {key: dup[key] for key in MERGE_FILL if keep.get(key) is None and dup.get(key) is not None}
    fill["last_seen"] = max(keep["last_seen"], dup["last_seen"])
    if dup.get("status") == "shortlisted" and keep.get("status") == "new":
        fill["status"] = "shortlisted"
    db.update("jobs", keep["id"], fill, conn=conn)
    db.update("jobs", dup["id"], {"status": "closed"}, conn=conn)
    for table in REPOINT_TABLES:
        conn.execute(f"UPDATE {table} SET job_id = ? WHERE job_id = ?", (keep["id"], dup["id"]))
    keep.update(fill)
    return [(dup["id"], f"Merged into job {keep['id']} as a duplicate."),
            (keep["id"], f"Job {dup['id']} ({dup['title']}) merged into this job.")]


def _plan_merges(conn: sqlite3.Connection, apply: bool) -> tuple[list[dict], list[dict], list]:
    rows = db.query("SELECT * FROM jobs WHERE status != 'closed' ORDER BY id", conn=conn)
    merges, skipped, notes = [], [], []
    for group in dedup.find_duplicates(rows):
        keep = group["keep"]
        for dup in group["duplicates"]:
            item = clean_fields({"keep": keep["id"], "duplicate": dup["id"], "keep_title": keep["title"],
                                 "duplicate_title": dup["title"], "company": keep["company"]})
            if _has_application(conn, dup["id"]):
                skipped.append({**item, "reason": "duplicate has an application; merge it by hand"})
                continue
            if apply:
                notes += _merge(conn, keep, dup)
            merges.append(item)
    return merges, skipped, notes


def cmd_dedup(args) -> Result:
    backup_path = None if args.dry_run else backup.before_bulk_change("job-dedup")
    conn = _open()
    try:
        merges, skipped, notes = _plan_merges(conn, apply=not args.dry_run)
        if merges and not args.dry_run:
            audit.log("job.dedup", "jobs", approval="user", details={"merges": merges}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    for job_id, text in notes:  # files only after the database commit
        intake.append_note(job_id, text, kind="merge")
    data = {"dry_run": bool(args.dry_run), "merges": merges, "skipped": skipped, "backup": backup_path}
    verb = "would merge" if args.dry_run else "merged"
    lines = [f"{verb} {len(merges)} duplicate(s)"]
    lines += [f"- #{m['duplicate']} {m['duplicate_title']} -> #{m['keep']} {m['keep_title']}" for m in merges]
    lines += [f"- skipped #{s['duplicate']}: {s['reason']}" for s in skipped]
    return Result(data=data, text="\n".join(lines))


# --------------------------------------------------------------------------- note


def cmd_note(args) -> Result:
    conn = _open()
    try:
        load_job(conn, args.id)
        text = read_text_arg("-", "note") if args.text == "-" else args.text
        if not text.strip():
            raise UsageError("the note is empty")
        saved = intake.append_note(args.id, text, kind=args.kind, source=args.source)
        audit.log("job.note", f"jobs/{args.id}", details={"kind": args.kind, "source": args.source,
                  "chars": len(text)}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    return Result(data=saved, text=f"Saved {args.kind} for job {args.id} in {saved['path']}")
