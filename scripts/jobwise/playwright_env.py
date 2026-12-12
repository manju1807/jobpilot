"""Is the jobwise-browser's Playwright installed? Read-only facts for `doctor`.

The jobwise-browser runs ``npx -y @playwright/mcp@<pinned>`` under Node, so Node answers:
integrations/browser/probe.mjs reports the npx cache folder holding the pinned package and
the Chromium builds Playwright has installed. (A Microsoft Store Python sees a virtualised
AppData and would miss both.) Nothing here downloads or installs anything.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import deps, paths

PROBE = Path("integrations") / "browser" / "probe.mjs"
PROBE_TIMEOUT = 20
MAX_PROBE_OUTPUT = 64 * 1024
CLAUDE_PLUGINS_FILE = Path(".claude") / "plugins" / "installed_plugins.json"


def probe() -> dict | None:
    """The probe's JSON, or None when Node or the probe is missing or fails."""
    node = deps.which_outside_cwd("node")
    script = paths.plugin_root() / PROBE
    if not node or not script.is_file():
        return None
    try:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("NODE_")}
        done = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=PROBE_TIMEOUT,
                              cwd=str(script.parent), env=env, check=False)
        ok = done.returncode == 0 and len(done.stdout) <= MAX_PROBE_OUTPUT
        data = json.loads(done.stdout) if ok else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def claude_playwright_plugin(home: Path | None = None) -> str | None:
    """The Claude Code playwright plugin's id if installed (informational only)."""
    try:
        data = json.loads(((home or Path.home()) / CLAUDE_PLUGINS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    plugins = data.get("plugins") if isinstance(data, dict) else None
    return next((key for key in plugins or {} if str(key).split("@", 1)[0] == "playwright"), None)


def sandboxed_python() -> bool:
    """True for the Microsoft Store Python, whose processes (and their children) see a private AppData."""
    return sys.platform == "win32" and "WindowsApps" in sys.prefix


def probe_command() -> str:
    return f'node "{paths.plugin_root() / PROBE}"'
