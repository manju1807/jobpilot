"""Handlers for `resume template`, `resume render` and `resume use` (registered in commands/resume.py).

* `template` writes resume data to edit: the fictional example, or a skeleton from the
  verified profile (`--from-profile`).
* `render` turns resume data into .tex (the Jobwise template), .md, .docx and .pdf, and
  can register the result as an original or tailored resume.
* `use` makes one registered resume the fixed resume for every application
  (`resume_mode` = fixed), or goes back to per-job tailoring with `--clear`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .. import audit, db, paths
from ..output import Result, UsageError, ValidationError
from ..profile import resumes, store
from . import data as resume_data
from . import docx_out, latex, markdown, pdf

FORMATS = ("tex", "md", "docx", "pdf")
DEFAULT_FORMATS = "tex,md"
REGISTER_PREFERENCE = ("pdf", "docx", "md")
DATA_FOLDER = ("resumes", "data")
RENDER_FOLDER = ("resumes", "rendered")
DEFAULT_DATA_NAME = "resume.json"
OVERLEAF_HINT = ("no TeX engine installed: upload the .tex file to Overleaf (New Project > Upload Project, "
                 "Menu > Compiler > XeLaTeX) and download the PDF, or install tectonic")
_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


# ------------------------------------------------------------------- template


def cmd_template(args) -> Result:
    if args.from_profile:
        conn = db.connect()
        try:
            content = resume_data.from_profile(store.all_facts(conn))
        finally:
            conn.close()
    else:
        content = resume_data.load_example()
    target = Path(args.out).expanduser() if args.out else paths.workspace_dir().joinpath(*DATA_FOLDER, DEFAULT_DATA_NAME)
    if target.exists() and not args.force:
        raise UsageError(f"{target} already exists: pass --force to replace it, or --out for another file")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    source = "profile" if args.from_profile else "example"
    return Result(data={"path": str(target), "source": source, "template": str(resume_data.template_path())},
                  text=f"Wrote resume data ({source}) to {target}")


# --------------------------------------------------------------------- render


def _formats(raw: str) -> list[str]:
    chosen = [part.strip().lower() for part in raw.split(",") if part.strip()]
    unknown = [part for part in chosen if part not in FORMATS]
    if unknown or not chosen:
        raise UsageError(f"--format takes a comma list of {', '.join(FORMATS)}")
    if "pdf" in chosen and "tex" not in chosen:
        chosen.insert(0, "tex")  # the PDF is compiled from the .tex
    return list(dict.fromkeys(chosen))


def _out_dir(args, stem: str) -> Path:
    if args.out:
        return Path(args.out).expanduser()
    return paths.workspace_dir().joinpath(*RENDER_FOLDER, stem)


def _write_outputs(content: dict, formats: list[str], folder: Path, stem: str) -> tuple[dict, list[dict]]:
    written, skipped = {}, []
    folder.mkdir(parents=True, exist_ok=True)
    if "tex" in formats:
        written["tex"] = folder / f"{stem}.tex"
        written["tex"].write_text(latex.render(content), encoding="utf-8", newline="\n")
    if "md" in formats:
        written["md"] = folder / f"{stem}.md"
        written["md"].write_text(markdown.render(content), encoding="utf-8", newline="\n")
    if "docx" in formats:
        written["docx"] = docx_out.write(content, folder / f"{stem}.docx")
    if "pdf" in formats:
        try:
            engine = pdf.compile_pdf(written["tex"], folder / f"{stem}.pdf")
            written["pdf"] = folder / f"{stem}.pdf"
            skipped_engine = engine["engine"]
        except FileNotFoundError:
            skipped.append({"format": "pdf", "reason": OVERLEAF_HINT})
            skipped_engine = None
        if skipped_engine:
            written["pdf_engine"] = skipped_engine
    return written, skipped


def _register(args, written: dict) -> dict | None:
    if not args.register:
        return None
    best = next((written[f] for f in REGISTER_PREFERENCE if f in written), None)
    if best is None:
        raise UsageError("--register needs a pdf, docx or md output: add one to --format")
    conn = db.connect()
    try:
        row, created = resumes.register(conn, str(best), label=args.label, kind=args.kind,
                                        parent_id=args.parent, job_id=args.job)
        if created:
            audit.log("resume.add", row["path"], conn=conn, details={
                "resume_id": row["id"], "kind": row["kind"], "parent_id": row["parent_id"],
                "job_id": row["job_id"], "sha256": row["sha256"], "rendered": True})
        conn.commit()
    finally:
        conn.close()
    return {**row, "created": created}


def cmd_render(args) -> Result:
    formats = _formats(args.format)
    if args.register:
        db.connect().close()  # fail fast (exit 4) before writing anything
    content = resume_data.load(args.data)
    stem = _NAME_RE.sub("-", args.name or Path(args.data).stem).strip("-") or "resume"
    folder = _out_dir(args, stem)
    written, skipped = _write_outputs(content, formats, folder, stem)
    registered = _register(args, written)
    if paths.db_path().exists():
        audit.log("resume.render", str(folder), details={"formats": sorted(k for k in written if k in FORMATS),
                                                         "registered": registered and registered["id"]})
    files = {key: str(value) for key, value in written.items() if key in FORMATS}
    data = {"files": files, "skipped": skipped, "pdf_engine": written.get("pdf_engine"),
            "registered": registered}
    lines = [f"{key}: {value}" for key, value in files.items()] + [f"skipped {s['format']}: {s['reason']}" for s in skipped]
    if registered:
        lines.append(f"registered resume {registered['id']} ({registered['kind']})")
    return Result(data=data, text="\n".join(lines))


# ------------------------------------------------------------------------ use


def cmd_use(args) -> Result:
    if args.clear == (args.id is not None):
        raise UsageError("give a resume id, or --clear to go back to tailoring per job")
    conn = db.connect()
    try:
        if args.clear:
            updates = {"resume_mode": "tailor", "fixed_resume_id": None}
            row = None
        else:
            row = db.get("resumes", args.id, conn=conn)
            if row is None:
                raise ValidationError(f"resume {args.id} not found: see resume list")
            updates = {"resume_mode": "fixed", "fixed_resume_id": args.id}
        old = {key: paths.load_config().get(key) for key in updates}
        paths.save_config({**paths.read_config_file(), **updates})
        audit.log("config.set", "resume_mode", details={"old": old, "new": updates}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    text = ("Tailoring per job again (resume_mode = tailor)" if row is None
            else f"Every application now uses resume {row['id']}: {row['path']}")
    return Result(data={**updates, "resume": row}, text=text)
