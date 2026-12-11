"""`browser config [--extension path] [--backend]` and `browser status` (package C).

``config`` writes ``<state>/playwright.json`` for the jobwise-browser MCP server
(``@playwright/mcp``) from integrations/browser/playwright.config.template.json:

* ``browser.browserName`` "chromium", ``launchOptions.channel`` "chromium" (Playwright's
  own Chromium build, which still honours ``--load-extension``), ``headless`` false;
* ``browser.userDataDir`` ``<state>/browser-profile`` (persistent; no ``isolated``);
* ``allowUnrestrictedFileAccess`` false (no file:// pages, no files outside the roots);
* with an extension: a stable copy in ``<state>/extension/<slug>/`` plus the
  ``--disable-extensions-except`` and ``--load-extension`` launch args.

Copying an extension shows its manifest ``permissions`` and ``host_permissions`` and needs
``--confirm-permissions`` (or a "y" at the prompt in an interactive terminal). Sources
with symlinks or junctions, and sources that contain the state dir, are refused. The new
copy is swapped in atomically: the old copy is renamed aside first and restored on error.

Backend ``chrome`` uses the installed Google Chrome (channel "chrome"). Branded Chrome
137+ ignores ``--load-extension``, so no extension args are added for it.
"""

from __future__ import annotations

import copy
import json
import os
import stat
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .. import audit, paths
from ..cli import group_parser
from ..output import Result, UsageError, ValidationError

BACKENDS = ("playwright", "chrome")
CHANNELS = {"playwright": "chromium", "chrome": "chrome"}
CONFIG_FILENAME = "playwright.json"
PROFILE_DIRNAME = "browser-profile"
OUTPUT_DIRNAME = "playwright-output"
EXTENSION_DIRNAME = "extension"
# Job Autofill India, built and shipped with the plugin; `--extension bundled` selects it.
BUNDLED_KEYWORD = "bundled"
BUNDLED_EXTENSION = Path("integrations") / "extension" / "job-autofill-india"
TEMPLATE = Path("integrations") / "browser" / "playwright.config.template.json"
LAUNCHER = Path("integrations") / "browser" / "launch.mjs"
EXTENSION_FLAGS = ("--disable-extensions-except=", "--load-extension=")
COPY_IGNORED = ("node_modules", ".git")
PERMISSION_KEYS = ("permissions", "host_permissions")
MANIFEST_V3 = 3
MAX_SLUG_CHARS = 40
RECONNECT_HINT = ("Restart Claude Code, or run /mcp and reconnect jobwise-browser, "
                  "so the browser restarts with the new config.")
CHROME_EXTENSION_NOTE = ("Branded Google Chrome 137+ ignores --load-extension, so the extension is "
                         "not loaded with backend 'chrome'. Use backend 'playwright' to load it.")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "browser", "configure the jobwise-browser (Playwright MCP)")
    config = verbs.add_parser("config", help="write <state>/playwright.json")
    config.add_argument("--extension", metavar="PATH",
                        help="unpacked MV3 extension folder (or its parent with a dist/ folder), "
                             f"or '{BUNDLED_KEYWORD}' for the built-in Job Autofill India")
    config.add_argument("--backend", choices=BACKENDS, help="playwright (Chromium) or chrome")
    config.add_argument("--confirm-permissions", action="store_true",
                        help="confirm the extension's manifest permissions (needed when not interactive)")
    config.set_defaults(func=cmd_config)
    status = verbs.add_parser("status", help="show the browser config, extension copy and MCP version")
    status.set_defaults(func=cmd_status)
    session = verbs.add_parser("session", help="start or end an apply session (guards other browser MCPs too)")
    session.add_argument("action", choices=("start", "end", "status"))
    session.add_argument("--minutes", type=int, default=SESSION_DEFAULT_MINUTES,
                         help=f"session length for start (1-{SESSION_MAX_MINUTES}, default {SESSION_DEFAULT_MINUTES})")
    session.set_defaults(func=cmd_session)


SESSION_FILE = "apply-session.json"
SESSION_DEFAULT_MINUTES = 120
SESSION_MAX_MINUTES = 480


def session_file() -> Path:
    return paths.state_dir() / SESSION_FILE


def _session_status() -> dict:
    from ..security import guard

    active = guard.apply_session_active(os.environ)
    data: dict = {"active": active, "file": str(session_file())}
    if active:
        data["expires_at"] = json.loads(session_file().read_text(encoding="utf-8"))["expires_at"]
    return data


def cmd_session(args) -> dict:
    """Start, end or show the apply session that widens the guard to every browser MCP."""
    if args.action == "status":
        return _session_status()
    if args.action == "end":
        session_file().unlink(missing_ok=True)
        audit.log("browser.session.end", str(session_file()), actor="user")
        return _session_status()
    if not 1 <= args.minutes <= SESSION_MAX_MINUTES:
        raise UsageError(f"--minutes must be between 1 and {SESSION_MAX_MINUTES}")
    expires = datetime.now(timezone.utc) + timedelta(minutes=args.minutes)
    session_file().parent.mkdir(parents=True, exist_ok=True)
    session_file().write_text(json.dumps({"expires_at": expires.isoformat()}) + "\n", encoding="utf-8")
    audit.log("browser.session.start", str(session_file()), actor="user",
              details={"minutes": args.minutes})
    return _session_status()


def config_file() -> Path:
    return paths.state_dir() / CONFIG_FILENAME


def load_template() -> dict:
    path = paths.plugin_root() / TEMPLATE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read the browser config template {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("browser"), dict):
        raise ValidationError(f"{path} must be a JSON object with a 'browser' object")
    return data


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:MAX_SLUG_CHARS].strip("-")
    return slug or "extension"


def read_manifest(folder: Path) -> dict:
    path = folder / "manifest.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read {path}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValidationError(f"{path} must contain a JSON object")
    if manifest.get("manifest_version") != MANIFEST_V3:
        raise ValidationError(f"{path} is not a Manifest V3 extension (manifest_version must be 3)")
    if not isinstance(manifest.get("name"), str) or not manifest["name"].strip():
        raise ValidationError(f"{path} has no extension name")
    return manifest


def bundled_extension_dir() -> Path:
    """The built Job Autofill India extension that ships inside the plugin."""
    folder = paths.plugin_root() / BUNDLED_EXTENSION
    if not (folder / "manifest.json").is_file():
        raise ValidationError(f"the bundled extension is missing from {folder}; reinstall the plugin")
    return folder


def find_extension_dir(raw: str) -> Path:
    """Return the folder holding manifest.json: ``path`` itself or ``path/dist``.

    The path is made absolute but not resolved, so check_source still sees a symlinked
    or junctioned folder as a link instead of following it.
    """
    if str(raw).strip().lower() == BUNDLED_KEYWORD:
        return bundled_extension_dir()
    base = Path(os.path.abspath(os.path.expandvars(os.path.expanduser(str(raw)))))
    if not base.is_dir():
        raise ValidationError(f"extension folder not found: {base}")
    for folder in (base, base / "dist"):
        if (folder / "manifest.json").is_file():
            return folder
    raise ValidationError(f"no manifest.json in {base} or {base / 'dist'}: build the extension first")


def manifest_permissions(manifest: dict) -> dict:
    """The manifest's ``permissions`` and ``host_permissions`` as lists of strings."""
    result = {}
    for key in PERMISSION_KEYS:
        value = manifest.get(key)
        result[key] = [str(item) for item in value] if isinstance(value, list) else []
    return result


def _is_link(path: Path) -> bool:
    """True for a symlink, or on Windows any reparse point such as a directory junction.

    Path.is_junction() only exists from Python 3.12, so read the attribute directly.
    """
    if path.is_symlink():
        return True
    try:
        attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def check_source(source: Path) -> None:
    """Refuse sources with symlinks or junctions, and sources that contain the state dir."""
    state = paths.state_dir().resolve()
    resolved = source.resolve()
    if resolved == state or resolved in state.parents:
        raise ValidationError(f"refusing to copy {source}: it contains the Jobwise state dir {state}")
    if _is_link(source):
        raise ValidationError(f"refusing to copy {source}: the extension folder is a symlink or junction")
    for root, dirs, files in os.walk(source, followlinks=False):
        dirs[:] = [name for name in dirs if name not in COPY_IGNORED]
        for name in (*dirs, *files):
            if _is_link(Path(root) / name):
                raise ValidationError(f"refusing to copy {source}: {Path(root) / name} is a symlink or junction")


def _swap_in(new: Path, target: Path, root: Path) -> None:
    """Move ``new`` to ``target``; an old copy is renamed aside first and restored on error."""
    aside_dir = Path(tempfile.mkdtemp(prefix=".old-", dir=str(root)))
    aside = aside_dir / "copy"
    try:
        if target.exists():
            os.replace(target, aside)
        try:
            os.replace(new, target)
        except OSError:
            if aside.exists():
                os.replace(aside, target)
            raise
    finally:
        shutil.rmtree(aside_dir, ignore_errors=True)


def copy_extension(source: Path, manifest: dict) -> Path:
    """Copy the extension to <state>/extension/<slug>/, replacing an older copy atomically."""
    root = paths.state_dir() / EXTENSION_DIRNAME
    target = root / slugify(manifest["name"])
    if source.resolve() == target.resolve():
        return target
    check_source(source)
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=str(root)))
    try:
        shutil.copytree(source, staging / "copy", symlinks=True, ignore=shutil.ignore_patterns(*COPY_IGNORED))
        _swap_in(staging / "copy", target, root)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def build_config(template: dict, backend: str, extension_dir: Path | None) -> dict:
    """Return the playwright.json content (a new dict; the template is not changed)."""
    config = copy.deepcopy(template)
    browser = config["browser"]
    browser["browserName"] = "chromium"
    browser["userDataDir"] = str(paths.state_dir() / PROFILE_DIRNAME)
    browser.pop("isolated", None)
    launch = browser.setdefault("launchOptions", {})
    launch["channel"] = CHANNELS[backend]
    launch["headless"] = False
    args = [arg for arg in launch.get("args", []) if not str(arg).startswith(EXTENSION_FLAGS)]
    if extension_dir is not None and backend == "playwright":
        args += [f"{flag}{extension_dir}" for flag in EXTENSION_FLAGS]
    launch["args"] = args
    config["allowUnrestrictedFileAccess"] = False
    # Console logs and screenshots go to the state dir, not the user's project folder.
    config["outputDir"] = str(paths.state_dir() / OUTPUT_DIRNAME)
    return config


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".playwright-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _permission_lines(name: str, permissions: dict) -> list[str]:
    return [f"Extension {name!r} asks for:",
            "  permissions: " + (", ".join(permissions["permissions"]) or "none"),
            "  host_permissions: " + (", ".join(permissions["host_permissions"]) or "none")]


def confirm_permissions(args, manifest: dict, permissions: dict) -> None:
    """Need --confirm-permissions, or a "y" at the prompt when run in a terminal."""
    if getattr(args, "confirm_permissions", False):
        return
    lines = _permission_lines(manifest["name"], permissions)
    if sys.stdin.isatty() and sys.stdout.isatty():
        sys.stderr.write("\n".join(lines) + "\n")
        if input("Load this extension with these permissions? [y/N] ").strip().lower() in ("y", "yes"):
            return
        raise UsageError("extension not loaded: permissions not confirmed")
    raise UsageError(
        "review the extension's permissions with the user, then re-run with --confirm-permissions. "
        + " ".join(lines),
        data={"needs_confirmation": True, "extension_name": manifest["name"], **permissions},
    )


def _resolve_extension(args, config: dict) -> tuple[Path | None, dict | None]:
    """Copy the extension (from --extension, else config extension_path) to its stable folder."""
    raw = args.extension
    source_raw = raw or config.get("extension_path")
    if not source_raw:
        return None, None
    try:
        source = find_extension_dir(source_raw)
    except ValidationError as exc:
        if raw:
            raise
        raise ValidationError(f"configured extension_path is unusable ({exc.message}); run "
                              "'browser config --extension <path>' or 'config set extension_path null'") from exc
    manifest = read_manifest(source)
    target = paths.state_dir() / EXTENSION_DIRNAME / slugify(manifest["name"])
    if source.resolve() != target.resolve():
        check_source(source)
        confirm_permissions(args, manifest, manifest_permissions(manifest))
    return copy_extension(source, manifest), manifest


def cmd_config(args) -> Result:
    config = paths.load_config()
    backend = args.backend or config.get("browser_backend") or "playwright"
    extension_dir, manifest = _resolve_extension(args, config)
    playwright = build_config(load_template(), backend, extension_dir)
    write_json(config_file(), playwright)
    updates = {"browser_backend": backend}
    if extension_dir is not None:
        updates["extension_path"] = str(extension_dir)
    paths.save_config({**paths.read_config_file(), **updates})
    loaded = extension_dir is not None and backend == "playwright"
    data = {
        "config_path": str(config_file()),
        "backend": backend,
        "user_data_dir": playwright["browser"]["userDataDir"],
        "extension_path": str(extension_dir) if extension_dir else None,
        "extension_name": manifest["name"] if manifest else None,
        "extension_permissions": manifest_permissions(manifest) if manifest else None,
        "extension_loaded": loaded,
        "warnings": [CHROME_EXTENSION_NOTE] if extension_dir and not loaded else [],
        "next_step": RECONNECT_HINT,
    }
    if paths.db_path().exists():
        audit.log("browser.config", str(config_file()),
                  details={"backend": backend, "extension": data["extension_name"],
                           "extension_permissions": data["extension_permissions"]})
    return Result(data=data, text=_config_text(data))


def _config_text(data: dict) -> str:
    lines = [f"Wrote {data['config_path']} (backend {data['backend']})."]
    if data["extension_path"]:
        state = "loaded" if data["extension_loaded"] else "copied but NOT loaded"
        lines.append(f"Extension {data['extension_name']!r} {state}: {data['extension_path']}")
        lines.extend(_permission_lines(data["extension_name"], data["extension_permissions"])[1:])
    lines.extend(f"Warning: {warning}" for warning in data["warnings"])
    lines.append(data["next_step"])
    return "\n".join(lines)


def pinned_mcp_version() -> str | None:
    """The @playwright/mcp version pinned in launch.mjs."""
    try:
        text = (paths.plugin_root() / LAUNCHER).read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"@playwright/mcp@(\d+\.\d+\.\d+)", text)
    return match.group(1) if match else None


def _read_playwright_config() -> tuple[dict | None, str | None]:
    path = config_file()
    if not path.exists():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{path} is not valid JSON: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("browser"), dict):
        return None, f"{path} has no 'browser' object"
    return data, None


def _extension_status(config: dict, launch_args: list) -> dict:
    configured = config.get("extension_path")
    folder = paths.expand(configured) if configured else None
    present = bool(folder and (folder / "manifest.json").is_file())
    name = version = None
    if present:
        try:
            manifest = read_manifest(folder)
            name, version = manifest.get("name"), manifest.get("version")
        except ValidationError:
            present = False
    loaded = bool(folder) and any(str(arg).startswith("--load-extension=") for arg in launch_args)
    return {"path": str(folder) if folder else None, "copy_present": present, "name": name,
            "version": version, "in_launch_args": loaded, "bundled": _bundled_summary()}


def _bundled_summary() -> dict | None:
    """Name and version of the built-in extension, or None if the plugin lacks it."""
    try:
        manifest = read_manifest(bundled_extension_dir())
    except ValidationError:
        return None
    return {"name": manifest.get("name"), "version": manifest.get("version")}


def cmd_status(args) -> Result:
    config = paths.load_config()
    playwright, problem = _read_playwright_config()
    browser = playwright["browser"] if playwright else {}
    launch = browser.get("launchOptions") or {}
    version = pinned_mcp_version()
    data = {
        "config_path": str(config_file()),
        "config_present": playwright is not None,
        "config_problem": problem,
        "backend": config.get("browser_backend"),
        "channel": launch.get("channel"),
        "user_data_dir": browser.get("userDataDir"),
        "extension": _extension_status(config, list(launch.get("args", []))),
        "mcp_package": f"@playwright/mcp@{version}" if version else None,
        "reminder": RECONNECT_HINT,
    }
    return Result(data=data, text=_status_text(data))


def _status_text(data: dict) -> str:
    present = "present" if data["config_present"] else (data["config_problem"] or "not created yet")
    ext = data["extension"]
    if ext["path"]:
        copy_state = "copy present" if ext["copy_present"] else "copy MISSING"
        loaded = "loaded" if ext["in_launch_args"] else "not in launch args"
        ext_line = f"extension: {ext['name'] or ext['path']} ({copy_state}, {loaded})"
    else:
        ext_line = "extension: none configured"
    return "\n".join([
        f"browser config: {data['config_path']} ({present})",
        f"backend: {data['backend']} (channel {data['channel'] or '-'})",
        ext_line,
        f"MCP server: {data['mcp_package'] or 'unknown'}",
        data["reminder"],
    ])
