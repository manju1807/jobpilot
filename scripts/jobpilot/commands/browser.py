"""`browser config [--extension path] [--backend]` and `browser status` (package C).

``config`` writes ``<state>/playwright.json`` for the jobpilot-browser MCP server
(``@playwright/mcp``) from integrations/browser/playwright.config.template.json:

* ``browser.browserName`` "chromium", ``launchOptions.channel`` "chromium" (Playwright's
  own Chromium build, which still honours ``--load-extension``), ``headless`` false;
* ``browser.userDataDir`` ``<state>/browser-profile`` (persistent; no ``isolated``);
* with an extension: a stable copy in ``<state>/extension/<slug>/`` plus the
  ``--disable-extensions-except`` and ``--load-extension`` launch args.

Backend ``chrome`` uses the installed Google Chrome (channel "chrome"). Branded Chrome
137+ ignores ``--load-extension``, so no extension args are added for it.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .. import audit, paths
from ..cli import group_parser
from ..output import Result, ValidationError

BACKENDS = ("playwright", "chrome")
CHANNELS = {"playwright": "chromium", "chrome": "chrome"}
CONFIG_FILENAME = "playwright.json"
PROFILE_DIRNAME = "browser-profile"
EXTENSION_DIRNAME = "extension"
TEMPLATE = Path("integrations") / "browser" / "playwright.config.template.json"
LAUNCHER = Path("integrations") / "browser" / "launch.mjs"
EXTENSION_FLAGS = ("--disable-extensions-except=", "--load-extension=")
MANIFEST_V3 = 3
MAX_SLUG_CHARS = 40
RECONNECT_HINT = ("Restart Claude Code, or run /mcp and reconnect jobpilot-browser, "
                  "so the browser restarts with the new config.")
CHROME_EXTENSION_NOTE = ("Branded Google Chrome 137+ ignores --load-extension, so the extension is "
                         "not loaded with backend 'chrome'. Use backend 'playwright' to load it.")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "browser", "configure the jobpilot-browser (Playwright MCP)")
    config = verbs.add_parser("config", help="write <state>/playwright.json")
    config.add_argument("--extension", metavar="PATH",
                        help="unpacked MV3 extension folder (or its parent with a dist/ folder)")
    config.add_argument("--backend", choices=BACKENDS, help="playwright (Chromium) or chrome")
    config.set_defaults(func=cmd_config)
    status = verbs.add_parser("status", help="show the browser config, extension copy and MCP version")
    status.set_defaults(func=cmd_status)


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


def find_extension_dir(raw: str) -> Path:
    """Return the folder holding manifest.json: ``path`` itself or ``path/dist``."""
    base = paths.expand(raw)
    if not base.is_dir():
        raise ValidationError(f"extension folder not found: {base}")
    for folder in (base, base / "dist"):
        if (folder / "manifest.json").is_file():
            return folder
    raise ValidationError(f"no manifest.json in {base} or {base / 'dist'}: build the extension first")


def copy_extension(source: Path, manifest: dict) -> Path:
    """Copy the extension to <state>/extension/<slug>/, replacing an older copy."""
    root = paths.state_dir() / EXTENSION_DIRNAME
    target = root / slugify(manifest["name"])
    if source.resolve() == target.resolve():
        return target
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=str(root)))
    try:
        shutil.copytree(source, staging / "copy", ignore=shutil.ignore_patterns("node_modules", ".git"))
        if target.exists():
            shutil.rmtree(target)
        os.replace(staging / "copy", target)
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


def _resolve_extension(raw: str | None, config: dict) -> tuple[Path | None, dict | None]:
    """Copy the extension (from --extension, else config extension_path) to its stable folder."""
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
    return copy_extension(source, manifest), manifest


def cmd_config(args) -> Result:
    config = paths.load_config()
    backend = args.backend or config.get("browser_backend") or "playwright"
    extension_dir, manifest = _resolve_extension(args.extension, config)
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
        "extension_loaded": loaded,
        "warnings": [CHROME_EXTENSION_NOTE] if extension_dir and not loaded else [],
        "next_step": RECONNECT_HINT,
    }
    if paths.db_path().exists():
        audit.log("browser.config", str(config_file()),
                  details={"backend": backend, "extension": data["extension_name"]})
    return Result(data=data, text=_config_text(data))


def _config_text(data: dict) -> str:
    lines = [f"Wrote {data['config_path']} (backend {data['backend']})."]
    if data["extension_path"]:
        state = "loaded" if data["extension_loaded"] else "copied but NOT loaded"
        lines.append(f"Extension {data['extension_name']!r} {state}: {data['extension_path']}")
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
    name = None
    if present:
        try:
            name = read_manifest(folder).get("name")
        except ValidationError:
            present = False
    loaded = bool(folder) and any(str(arg).startswith("--load-extension=") for arg in launch_args)
    return {"path": str(folder) if folder else None, "copy_present": present, "name": name,
            "in_launch_args": loaded}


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
