"""`resume` group: register, list, score, ATS preview, tailor-check, template, render and use (architecture.md sections 11-12).

`score`, `ats-preview` and `tailor-check` are read-only. `score` and `ats-preview` work
on a file path without an initialised workspace; resume ids and `--jd` need the
database. `tailor-check` exits with code 2 when the tailored resume has unsupported
claims.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import audit, db, paths
from ..cli import group_parser
from ..io_utils import read_text_arg
from ..output import EXIT_VALIDATION, Result, ValidationError
from ..profile import extract, resumes, sections, store, tailor
from ..profile import text as doc_text
from ..render import commands as render_commands
from ..scoring import jdmatch
from ..scoring import resume as scoring

PREVIEW_ENTRIES = 10


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "resume", "register, score and check resumes")
    add = verbs.add_parser("add", help="register a resume file (copied into the workspace)")
    add.add_argument("path")
    add.add_argument("--label")
    add.add_argument("--kind", choices=resumes.KINDS, default="original")
    add.add_argument("--parent", type=int, help="original resume id (required for --kind tailored)")
    add.add_argument("--job", type=int, help="job id a tailored resume targets")
    add.set_defaults(func=cmd_add)
    lst = verbs.add_parser("list", help="list registered resumes")
    lst.set_defaults(func=cmd_list)
    score = verbs.add_parser("score", help="100-point resume score with top 5 fixes")
    score.add_argument("resume", help="resume id or file path")
    score.add_argument("--jd", type=int, help="job id to score the JD match against")
    score.add_argument("--judgments", help="JSON object or path to a JSON file with D3/H1/H2 scores")
    score.set_defaults(func=cmd_score)
    preview = verbs.add_parser("ats-preview", help="show what an ATS extracts from a resume file")
    preview.add_argument("path")
    preview.set_defaults(func=cmd_ats_preview)
    check = verbs.add_parser("tailor-check", help="list claims in a tailored resume that are not backed")
    check.add_argument("original", help="original resume id or path")
    check.add_argument("tailored", help="tailored resume id or path")
    check.set_defaults(func=cmd_tailor_check)
    _register_render(verbs)


def _register_render(verbs) -> None:
    template = verbs.add_parser("template", help="write resume data to edit: the example, or a skeleton from your profile")
    template.add_argument("--from-profile", dest="from_profile", action="store_true",
                          help="prefill header, roles, education and skills from usable profile facts")
    template.add_argument("--out", help="data file to write (default: <workspace>/resumes/data/resume.json)")
    template.add_argument("--force", action="store_true", help="replace the file when it exists")
    template.set_defaults(func=render_commands.cmd_template)
    render = verbs.add_parser("render", help="render resume data with the Jobwise template (tex, md, docx, pdf)")
    render.add_argument("data", help="resume data JSON (schemas/resume-data.schema.json)")
    render.add_argument("--format", default=render_commands.DEFAULT_FORMATS,
                        help=f"comma list of {', '.join(render_commands.FORMATS)} (default {render_commands.DEFAULT_FORMATS}); "
                             "pdf needs a local TeX engine")
    render.add_argument("--out", help="output folder (default: <workspace>/resumes/rendered/<name>)")
    render.add_argument("--name", help="file name stem (default: the data file's name)")
    render.add_argument("--register", action="store_true", help="register the pdf, docx or md as a resume")
    render.add_argument("--label")
    render.add_argument("--kind", choices=resumes.KINDS, default="original")
    render.add_argument("--parent", type=int, help="original resume id (required for --kind tailored)")
    render.add_argument("--job", type=int, help="job id a tailored resume targets")
    render.set_defaults(func=render_commands.cmd_render)
    use = verbs.add_parser("use", help="use one resume for every application, or --clear to tailor per job")
    use.add_argument("id", type=int, nargs="?", help="registered resume id")
    use.add_argument("--clear", action="store_true", help="go back to tailoring per job")
    use.set_defaults(func=render_commands.cmd_use)


def _optional_conn():
    return db.connect() if paths.db_path().exists() else None


def cmd_add(args) -> Result:
    doc_text.check_path(args.path)
    conn = db.connect()
    try:
        row, created = resumes.register(conn, args.path, label=args.label, kind=args.kind,
                                        parent_id=args.parent, job_id=args.job)
        if created:
            audit.log("resume.add", row["path"], conn=conn, details={
                "resume_id": row["id"], "kind": row["kind"], "parent_id": row["parent_id"],
                "job_id": row["job_id"], "sha256": row["sha256"]})
        conn.commit()
    finally:
        conn.close()
    verb = "Registered" if created else "Already registered"
    return Result(data={**row, "created": created},
                  text=f"{verb} resume {row['id']} ({row['kind']}): {row['path']}")


def cmd_list(args) -> Result:
    rows = db.query("SELECT * FROM resumes ORDER BY id")
    lines = [f"{r['id']:>3}  {r['kind']:<8}  {r['label'] or '-':<24}  parent={r['parent_id'] or '-'}  "
             f"job={r['job_id'] or '-'}  {r['path']}" for r in rows]
    return Result(data=rows, text="\n".join(lines) or "No resumes registered yet.")


# ---------------------------------------------------------------------- score


def load_judgments(raw: str | None) -> Any:
    if raw is None:
        return None
    text = raw.strip()
    if not text.startswith("{"):
        text = read_text_arg(text, "--judgments")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"--judgments is not valid JSON: {exc}") from exc


def load_jd(conn, job_id: int) -> dict:
    job = db.get("jobs", job_id, conn=conn)
    if job is None:
        raise ValidationError(f"no job with id {job_id}")
    if not (job.get("jd_text") or "").strip():
        raise ValidationError(f"job {job_id} has no JD text to match against")
    terms = jdmatch.extract_terms(job["jd_text"])
    if job.get("title"):
        terms = {**terms, "title": job["title"]}
    return terms


def _resolve_inputs(args) -> tuple[str, dict | None]:
    needs_db = args.resume.isdigit() or args.jd is not None
    conn = db.connect() if needs_db else None
    try:
        path, _ = resumes.resolve(conn, args.resume)
        jd = load_jd(conn, args.jd) if args.jd is not None else None
    finally:
        if conn is not None:
            conn.close()
    return path, jd


def cmd_score(args) -> Result:
    judgments = load_judgments(args.judgments)
    scoring.normalise_judgments(judgments)
    path, jd = _resolve_inputs(args)
    doc_text.require_reader(path)
    document = doc_text.read_document(path)
    result = scoring.score_resume(document.text, document=document, jd=jd, judgments=judgments)
    result = {"resume": str(Path(path)), **result}
    return Result(data=result, text=score_text(result))


def score_text(result: dict) -> str:
    lines = [f"Resume score: {result['total']}/100 ({result['band']})"
             + ("" if result["jd_included"] else " - no JD, scored out of 80 and rescaled")]
    if not result["gate"]["passed"]:
        lines.append("PARSE GATE FAILED (score capped at 40): " + "; ".join(result["gate"]["reasons"]))
    lines.append("")
    lines.append(f"{'Category':<30} {'Points':>8}")
    lines += [f"{c['name']:<30} {c['points']:>5}/{c['max']}" for c in result["categories"]]
    lines.append("")
    for check in result["checks"]:
        mark = "PASS" if check["passed"] else "FIX "
        tag = " (provisional)" if check["provisional"] else (" (judged)" if check["judged"] else "")
        lines.append(f"[{mark}] {check['id']} {check['name']}: {check['points']}/{check['max']}{tag} - "
                     f"{check['detail']}")
    lines.append("")
    lines.append("Top fixes:")
    lines += [f"{i}. [{f['id']}] {f['fix']}" for i, f in enumerate(result["top_fixes"], start=1)]
    if result["judgments_pending"]:
        lines.append(f"Pending model judgments: {', '.join(result['judgments_pending'])}")
    return "\n".join(lines)


# ---------------------------------------------------------------- ats preview


def ats_preview(document: doc_text.Document) -> dict:
    parsed = sections.parse(document.text)
    facts = extract.extract_facts(document.text)
    ctx = scoring.build_context(document.text, document)
    gate = scoring.gate(ctx)
    warnings = [*document.warnings, *gate["reasons"], *scoring.layout_problems(ctx)]
    if parsed.headings:
        warnings.append("non-standard headings (ATS may not map them): " + ", ".join(parsed.headings))
    if document.header_footer_text:
        warnings.append("text in the page header/footer (often dropped by ATS): "
                        + document.header_footer_text.replace("\n", " | ")[:200])
    contact_keys = ("identity.name", "contact.email", "contact.phone", "location.current_city",
                    "links.linkedin", "links.github", "links.portfolio")
    return {
        "path": document.path, "kind": document.kind, "pages": document.pages,
        "characters": len(document.text), "words": ctx.words,
        "sections": [{"name": s.name, "heading": s.heading, "lines": len(s.lines)} for s in parsed.sections],
        "contact": {key.split(".", 1)[1]: facts.get(key) for key in contact_keys},
        "experience": facts.get("experience.entries", [])[:PREVIEW_ENTRIES],
        "education": facts.get("education.entries", []),
        "skills": [v["name"] for k, v in facts.items() if k.startswith("skills.")],
        "warnings": warnings, "parse_gate_passed": gate["passed"], "text": document.text,
    }


def cmd_ats_preview(args) -> Result:
    doc_text.check_path(args.path)
    doc_text.require_reader(args.path)
    preview = ats_preview(doc_text.read_document(args.path))
    lines = [f"What an ATS sees in {Path(preview['path']).name} ({preview['kind']}, "
             f"{preview['characters']} chars, {preview['words']} words)"]
    lines.append("Contact: " + ", ".join(f"{k}={v or '-'}" for k, v in preview["contact"].items()))
    lines.append("Sections: " + (", ".join(f"{s['heading']} -> {s['name']}" for s in preview["sections"])
                                 or "none detected"))
    lines += [f"Role: {e.get('title') or '?'} @ {e.get('company') or '?'} "
              f"({e.get('start') or '?'} - {e.get('end') or ('present' if e.get('current') else '?')})"
              for e in preview["experience"]]
    lines.append("Skills detected: " + (", ".join(preview["skills"]) or "none"))
    lines += [f"warning: {w}" for w in preview["warnings"]]
    lines += ["", "--- extracted text ---", preview["text"]]
    return Result(data=preview, text="\n".join(lines))


# ---------------------------------------------------------------- tailor-check


def _read_ref(conn, ref: str) -> str:
    path, _ = resumes.resolve(conn, ref)
    doc_text.check_path(path)
    doc_text.require_reader(path)
    return doc_text.read_document(path).text


def cmd_tailor_check(args) -> Result:
    conn = _optional_conn()
    try:
        original = _read_ref(conn, args.original)
        tailored_text = _read_ref(conn, args.tailored)
        facts = store.all_facts(conn) if conn is not None else []
    finally:
        if conn is not None:
            conn.close()
    result = tailor.check_claims(original, tailored_text, facts)
    if result["ok"]:
        return Result(data=result, text=tailor.summarise(result))
    count = len(result["unsupported_claims"])
    return Result(data=result, text=tailor.summarise(result), exit_code=EXIT_VALIDATION,
                  error=f"{count} unsupported claim(s): remove them or confirm the facts first")
