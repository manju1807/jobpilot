"""Root verbs: init, doctor, status, export, delete-all (package F)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

from .. import __version__, audit, db, deps, paths, playwright_env
from ..output import Result, UsageError, ValidationError, say
from . import config as config_cmd

WORKSPACE_MARKER = ".jobwise-workspace"

COUNTED_TABLES = (
    "candidate_facts",
    "resumes",
    "jobs",
    "assessments",
    "applications",
    "contacts",
    "outreach",
    "interviews",
    "offers",
    "audit_events",
)


def register(subparsers) -> None:
    init = subparsers.add_parser("init", help="create the workspace, state dir and database")
    init.set_defaults(func=cmd_init)

    doctor = subparsers.add_parser("doctor", help="check the installation and print fixes")
    doctor.set_defaults(func=cmd_doctor)

    status = subparsers.add_parser("status", help="summarise the workspace")
    status.set_defaults(func=cmd_status)

    export = subparsers.add_parser("export", help="export every table as JSON plus profile files")
    export.add_argument("--out", metavar="DIR", help="target folder (default: <workspace>/exports/<timestamp>)")
    export.set_defaults(func=cmd_export)

    delete = subparsers.add_parser("delete-all", help="permanently delete the workspace data")
    delete.add_argument("--yes", action="store_true", help="confirm the deletion")
    delete.add_argument(
        "--include-state",
        action="store_true",
        help="also delete config.json, browser profile, extension copy and caps in the state dir",
    )
    delete.set_defaults(func=cmd_delete_all)


# --------------------------------------------------------------------------- init


def ensure_config(workspace: Path, explicit: bool) -> tuple[dict, bool]:
    """Write config.json defaults without overwriting existing values."""
    existing = paths.read_config_file()
    config = paths.load_config()
    if explicit or not config.get("workspace"):
        config["workspace"] = str(workspace)
    config["schema_version"] = db.latest_version()
    changed = config != existing
    if changed:
        paths.save_config(config)
    return config, changed


def write_marker(workspace: Path) -> bool:
    """Write <workspace>/.jobwise-workspace (delete-all needs it); True when it was created."""
    marker = workspace / WORKSPACE_MARKER
    if marker.is_file():
        return False
    marker.write_text(json.dumps({"format": "jobwise-workspace", "created_by": __version__}) + "\n",
                      encoding="utf-8")
    return True


def cmd_init(args) -> Result:
    workspace = paths.workspace_dir()
    state = paths.state_dir()
    created = []
    for folder in (workspace, state, *(workspace / sub for sub in paths.WORKSPACE_DIRS)):
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            created.append(str(folder))
    was_initialised = paths.db_path().exists()
    conn = db.connect(create=True)
    try:
        applied = db.migrate(conn)
        version = db.schema_version(conn)
        _, config_changed = ensure_config(workspace, explicit=bool(args.workspace))
        if write_marker(workspace):
            created.append(str(workspace / WORKSPACE_MARKER))
        if not was_initialised or applied:
            audit.log("init", str(workspace), details={"migrations": applied}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    data = {
        "workspace": str(workspace),
        "state_dir": str(state),
        "db": str(paths.db_path()),
        "schema_version": version,
        "already_initialised": was_initialised,
        "created": created,
        "config_updated": config_changed,
    }
    verb = "already initialised" if was_initialised else "initialised"
    text = f"Jobwise {verb}.\n  workspace: {workspace}\n  state dir: {state}\n  schema version: {version}"
    return Result(data=data, text=text)


# ------------------------------------------------------------------------- doctor


LEVELS = ("ok", "warn", "fail", "skip")
MIN_PYTHON = (3, 10)
MIN_NODE_MAJOR = 18
PROBE_TIMEOUT_SECONDS = 15


def _check(name: str, status: str, detail: str, fix: str | None = None) -> dict:
    return {"name": name, "status": status, "detail": detail, "fix": fix if status != "ok" else None}


def check_python() -> dict:
    version = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info[:2] >= MIN_PYTHON:
        return _check("python", "ok", f"Python {version} ({sys.executable})")
    return _check("python", "fail", f"Python {version} is too old", "Install Python 3.10 or newer.")


def check_uv() -> dict:
    uv = deps.find_uv()
    if uv:
        return _check("uv", "ok", "uv available: " + " ".join(uv))
    fix = "Optional: 'pip install uv' (or see docs.astral.sh/uv) to enable xlsx, PDF and docx support."
    return _check("uv", "warn", "uv not found", fix)


READERS = (("pdf", "pdfminer", "pdfminer.six"), ("docx", "docx", "python-docx"), ("xlsx", "openpyxl", "openpyxl"))


def check_readers() -> dict:
    """PDF, DOCX and XLSX support: installed, or installable on demand through uv."""
    missing = [label for label, module, _ in READERS if importlib.util.find_spec(module) is None]
    if not missing:
        return _check("readers", "ok", "PDF, DOCX and XLSX support installed")
    if deps.find_uv():
        return _check("readers", "ok", f"{', '.join(missing)} support loads through uv on first use")
    pips = " ".join(pip for label, _, pip in READERS if label in missing)
    return _check("readers", "warn", f"no {', '.join(missing)} support: Jobwise cannot read those resumes or files",
                  f"Install uv ('pip install uv'), or run 'pip install {pips}'.")


def check_tex() -> dict:
    """Optional TeX engine for `resume render --format pdf`."""
    from ..render import pdf

    engine = pdf.find_engine()
    if engine:
        return _check("tex", "ok", f"{engine[0]} found: resume PDFs render locally")
    return _check("tex", "skip", "no TeX engine (optional): resume PDFs come from Overleaf or the DOCX",
                  "Optional: install tectonic to render resume PDFs locally.")


def _tool_version(executable: str) -> str | None:
    try:
        probe = subprocess.run(
            [executable, "--version"], capture_output=True, text=True,
            timeout=PROBE_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return probe.stdout.strip() or None if probe.returncode == 0 else None


def check_node() -> list[dict]:
    fix = "Install Node.js 18 or newer from nodejs.org (needed only for the jobwise-browser)."
    node = deps.which_outside_cwd("node")
    version = _tool_version(node) if node else None
    if not version:
        node_check = _check("node", "warn", "node not found", fix)
    else:
        major = int(version.lstrip("v").split(".")[0]) if version.lstrip("v")[:1].isdigit() else 0
        status = "ok" if major >= MIN_NODE_MAJOR else "warn"
        node_check = _check("node", status, f"node {version}", fix)
    npx = deps.which_outside_cwd("npx")
    npx_check = _check("npx", "ok", f"npx at {npx}") if npx else _check("npx", "warn", "npx not found", fix)
    return [node_check, npx_check]


def check_workspace() -> dict:
    workspace = paths.workspace_dir()
    source = paths.workspace_source()
    if not workspace.is_dir():
        fix = "Run /jobwise:setup, or 'python scripts/jobwise.py init'."
        return _check("workspace", "fail", f"{workspace} does not exist (from {source})", fix)
    missing = [sub for sub in paths.WORKSPACE_DIRS if not (workspace / sub).is_dir()]
    if missing:
        return _check("workspace", "warn", f"{workspace}: missing {', '.join(missing)}", "Run init again.")
    return _check("workspace", "ok", f"{workspace} (from {source})")


def check_database() -> dict:
    path = paths.db_path()
    if not path.exists():
        return _check("database", "fail", f"{path} not found", "Run init to create the database.")
    try:
        conn = db.connect(migrate_schema=False)
    except Exception as exc:  # noqa: BLE001 - doctor reports every failure as a check
        return _check("database", "fail", f"cannot open {path}: {exc}", "Close other programs using it.")
    try:
        version, pending = db.schema_version(conn), db.pending_migrations(conn)
    finally:
        conn.close()
    if pending:
        return _check("database", "warn", f"schema v{version}, pending {pending}", "Run init to migrate.")
    return _check("database", "ok", f"schema v{version} at {path}")


def check_config() -> list[dict]:
    path = paths.config_path()
    if not path.exists():
        return [_check("config", "warn", f"{path} not found", "Run init to write the defaults.")]
    try:
        config = paths.load_config()
    except ValidationError as exc:
        return [_check("config", "fail", exc.message, f"Fix or delete {path}, then run init.")]
    problems = config_cmd.config_problems(config)
    if problems:
        return [_check("config", "warn", "; ".join(problems), "Use 'config set <key> <value>'.")]
    caps = ", ".join(f"{k} {v}/day" for k, v in sorted(config["daily_caps"].items()))
    return [_check("config", "ok", f"{path} (region {config['region']})"), _check("caps", "ok", caps)]


def _manifest_or_empty(folder: Path) -> dict:
    try:
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _check_extension_version(path: Path) -> dict:
    """ok, or warn when the loaded copy of the built-in extension is older than the bundle."""
    from .browser import BUNDLED_EXTENSION  # local import: browser imports ..cli at load time

    copy = _manifest_or_empty(path)
    bundled = _manifest_or_empty(paths.plugin_root() / BUNDLED_EXTENSION)
    label = f"{copy.get('name') or path} {copy.get('version') or ''}".strip()
    same = copy.get("name") and copy.get("name") == bundled.get("name")
    if same and copy.get("version") != bundled.get("version"):
        return _check("extension", "warn",
                      f"{label} is loaded; this plugin ships {bundled.get('version')}",
                      "Run /jobwise:add-extension to refresh it. Your extension data is kept.")
    return _check("extension", "ok", f"{label} ({path})")


def check_extension() -> dict:
    try:
        configured = paths.load_config().get("extension_path")
    except ValidationError:
        configured = None
    if not configured:
        return _check("extension", "skip", "no extension configured (optional)",
                      "Optional: run /jobwise:add-extension to load the built-in Job Autofill "
                      "India extension.")
    path = paths.expand(configured)
    if (path / "manifest.json").is_file():
        return _check_extension_version(path)
    return _check("extension", "warn", f"{path} has no manifest.json",
                  "Re-run /jobwise:add-extension (built-in extension, or your extension's "
                  "built folder).")


def check_browser_config() -> dict:
    path = paths.state_dir() / "playwright.json"
    if not path.exists():
        return _check("browser", "skip", f"{path} not created yet (optional)",
                      "Created automatically the first time the jobwise-browser starts.")
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _check("browser", "warn", f"{path} is not valid JSON: {exc}",
                      "Delete it; it is regenerated on the next browser start.")
    return _check("browser", "ok", str(path))


def check_playwright() -> list[dict]:
    """The jobwise-browser's Playwright MCP package and the Chromium build it drives."""
    found = playwright_env.probe()
    if found is None:
        return [_check("playwright", "skip", "not checked: needs Node.js (see the node check)",
                       "Install Node.js 18+, then run doctor again.")]
    spec = found.get("package") or "@playwright/mcp"
    if playwright_env.sandboxed_python() and not (found.get("cached") and found.get("chromium_installed")):
        return [_check("playwright", "skip", "not visible from the Microsoft Store Python (it sees a private "
                       "AppData folder)", f"Check from a terminal: {playwright_env.probe_command()}")]
    other = playwright_env.claude_playwright_plugin()
    note = f"; Claude Code plugin {other} is also installed (Jobwise uses its own jobwise-browser)" if other else ""
    if found.get("cached"):
        mcp = _check("playwright", "ok", f"{spec} in {found['cached']}{note}")
    else:
        mcp = _check("playwright", "warn", f"{spec} is not downloaded yet{note}",
                     f"Run 'npx -y {spec} --version' once with internet access, or start the jobwise-browser.")
    wanted, have = found.get("chromium_wanted"), found.get("chromium_installed") or []
    where = found.get("browsers_dir")
    fix = f"Run 'npx -y playwright@{found.get('playwright') or 'latest'} install chromium'."
    if have and (not wanted or wanted in have):
        chromium = _check("chromium", "ok", f"chromium-{wanted or have[-1]} in {where}")
    elif have:
        chromium = _check("chromium", "warn", f"{where} has chromium-{have[-1]}, the browser needs chromium-{wanted}",
                          fix)
    else:
        chromium = _check("chromium", "warn", f"no Playwright Chromium in {where}", fix)
    return [mcp, chromium]


def run_checks() -> list[dict]:
    return [
        check_python(), check_uv(), check_readers(), check_tex(), *check_node(), *check_playwright(),
        check_workspace(), check_database(), *check_config(), check_extension(), check_browser_config(),
    ]


def render_checks(checks: list[dict], summary: dict) -> str:
    lines = [f"Jobwise {__version__} doctor"]
    for check in checks:
        lines.append(f"  [{check['status']:>4}] {check['name']}: {check['detail']}")
        if check["fix"]:
            lines.append(f"         fix: {check['fix']}")
    lines.append(", ".join(f"{summary[level]} {level}" for level in LEVELS))
    return "\n".join(lines)


def cmd_doctor(args) -> Result:
    checks = run_checks()
    summary = {level: sum(1 for c in checks if c["status"] == level) for level in LEVELS}
    data = {"version": __version__, "healthy": summary["fail"] == 0, "summary": summary, "checks": checks}
    return Result(data=data, text=render_checks(checks, summary))


# ------------------------------------------------------------------------- status


def cmd_status(args) -> Result:
    conn = db.connect()
    try:
        counts = {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in COUNTED_TABLES}
        jobs = _group_counts(conn, "jobs")
        apps = _group_counts(conn, "applications")
        version = db.schema_version(conn)
    finally:
        conn.close()
    config = paths.load_config()
    data = {
        "workspace": str(paths.workspace_dir()),
        "workspace_source": paths.workspace_source(),
        "schema_version": version,
        "region": config["region"],
        "apply_mode": config["apply_mode"],
        "fit_threshold": config["fit_threshold"],
        "counts": counts,
        "jobs_by_status": jobs,
        "applications_by_status": apps,
    }
    return Result(data=data)


def _group_counts(conn, table: str) -> dict:
    rows = conn.execute(f'SELECT status, COUNT(*) FROM "{table}" GROUP BY status ORDER BY status')
    return {row[0]: row[1] for row in rows.fetchall()}


# ------------------------------------------------------------------------- export


def _export_target(out: str | None) -> Path:
    if out:
        target = paths.expand(out)
    else:
        stamp = db.utc_now().replace(":", "").replace("-", "")
        target = paths.workspace_dir() / "exports" / f"jobwise-export-{stamp}"
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValidationError(f"export folder must be new or empty: {target}")
    return target


def _write_tables(conn, target: Path) -> dict:
    tables = {}
    for table in db.table_names(conn):
        rows = db.query(f'SELECT * FROM "{table}" ORDER BY rowid', conn=conn)
        (target / f"{table}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        tables[table] = len(rows)
    return tables


def _copy_profile(target: Path) -> int:
    source = paths.workspace_dir() / "profile"
    if not source.is_dir():
        return 0
    shutil.copytree(source, target / "profile", dirs_exist_ok=True)
    return sum(1 for item in (target / "profile").rglob("*") if item.is_file())


def cmd_export(args) -> Result:
    conn = db.connect()
    try:
        target = _export_target(args.out)
        target.mkdir(parents=True, exist_ok=True)
        tables = _write_tables(conn, target)
        profile_files = _copy_profile(target)
        manifest = {
            "format": "jobwise-export",
            "version": 1,
            "jobwise_version": __version__,
            "exported_at": db.utc_now(),
            "schema_version": db.schema_version(conn),
            "tables": tables,
            "profile_files": profile_files,
        }
        (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        audit.log("export", str(target), approval="user", details={"tables": tables}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    data = {"out": str(target), "tables": tables, "profile_files": profile_files}
    return Result(data=data, text=f"Exported {len(tables)} tables and {profile_files} profile files to {target}")


# --------------------------------------------------------------------- delete-all


def _check_workspace_is_safe(workspace: Path) -> None:
    """Refuse to delete from a home folder or drive root, whatever the config says."""
    resolved = workspace.resolve()
    if resolved == Path.home().resolve() or resolved == Path(resolved.anchor):
        raise ValidationError(f"refusing to delete Jobwise data from {resolved}: it is a home or root folder")


def deletion_plan(include_state: bool) -> list[Path]:
    """Every existing path delete-all would remove.

    The workspace must hold the ``.jobwise-workspace`` marker that ``init`` writes, so a
    mistyped --workspace or a hand-edited config never points delete-all at an unrelated
    folder. Only Jobwise's own known items are listed; the marker goes last.
    """
    workspace = paths.workspace_dir()
    _check_workspace_is_safe(workspace)
    if not (workspace / WORKSPACE_MARKER).is_file():
        raise ValidationError(
            f"refusing to delete: {workspace} has no {WORKSPACE_MARKER} marker, so it is not a "
            "Jobwise workspace. If it is yours, run 'init' once (it adds the marker) and try again.",
            data={"would_delete": [], "deleted": []},
        )
    plan = [workspace / name for name in paths.WORKSPACE_DATA_ITEMS]
    if include_state:
        plan += [paths.state_dir() / name for name in paths.STATE_DATA_ITEMS]
    plan.append(workspace / WORKSPACE_MARKER)
    return [item for item in plan if item.exists() or item.is_symlink()]


def _remove(item: Path) -> None:
    if item.is_dir() and not item.is_symlink():
        shutil.rmtree(item)
    else:
        item.unlink()


def cmd_delete_all(args) -> Result:
    plan = deletion_plan(args.include_state)
    listing = [str(item) for item in plan]
    hint = "Export first with 'export --out <folder outside the workspace>' to keep a copy."
    if not args.yes:
        raise UsageError(
            "refusing to delete without --yes. " + hint,
            data={"would_delete": listing, "deleted": []},
        )
    if not plan:
        return Result(data={"deleted": []}, text="Nothing to delete.")
    say(args, "Deleting permanently:\n" + "\n".join(f"  {path}" for path in listing))
    for item in plan:
        _remove(item)
    text = f"Deleted {len(listing)} item(s). Jobwise data in {paths.workspace_dir()} is gone."
    return Result(data={"deleted": listing}, text=text)
