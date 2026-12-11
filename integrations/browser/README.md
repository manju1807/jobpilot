# jobwise-browser

The `jobwise-browser` MCP server gives Jobwise's apply skills a real, visible browser
with a persistent profile. It is optional: the Jobwise core works without it.

```
.mcp.json  ->  node "${CLAUDE_PLUGIN_ROOT}/integrations/browser/launch.mjs"
launch.mjs ->  npx -y @playwright/mcp@0.0.87 --config <state>/playwright.json
```

Requirements: Node.js 18 or newer with `npx` (Playwright MCP itself recommends Node 20+).
The first start downloads the pinned Playwright MCP package and, if needed, its
Chromium build. Run `npx -y @playwright/mcp@0.0.87 install-browser chromium` once if the browser is missing.

## Files

| File | Purpose |
|---|---|
| `launch.mjs` | Resolves the state dir (`JOBWISE_STATE`, else `~/.jobwise`), writes `playwright.json` from the template if it is missing, spawns Playwright MCP with stdio inherited, forwards signals and exit code. No dependencies. |
| `playwright.config.template.json` | Default Playwright MCP config. |
| `launch.test.mjs` | `node --test` unit tests (no network, no browser). pytest runs them when Node is installed. |

## Configuration

`python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" browser config` writes
`<state>/playwright.json`:

```json
{
  "browser": {
    "browserName": "chromium",
    "userDataDir": "<state>/browser-profile",
    "launchOptions": {
      "channel": "chromium",
      "headless": false,
      "args": [
        "--disable-extensions-except=<state>/extension/<slug>",
        "--load-extension=<state>/extension/<slug>"
      ]
    }
  }
}
```

- `userDataDir` is a persistent profile and `isolated` is never set. The user signs in to
  job sites by hand, once; Jobwise never types passwords.
- `headless` is false, so the user always sees what the browser does and clicks the
  final submit.
- The two extension args are present only when an extension is configured.

After any change, restart Claude Code or run `/mcp` and reconnect `jobwise-browser`.
`browser status` shows the config, the extension copy and the pinned MCP version.

## Backends

| Backend | `launchOptions.channel` | Extension loading | Use when |
|---|---|---|---|
| `playwright` (default) | `chromium` | Yes, via `--load-extension` | Normal use, and always with the autofill extension (built-in Job Autofill India or your own) |
| `chrome` | `chrome` (installed Google Chrome) | No | A site works only in branded Chrome and you do not need the extension |

Switch with `browser config --backend playwright|chrome`. Both backends use the same
`browser-profile` folder; switching between Chromium and Chrome can make Chrome upgrade
the profile, so pick one and keep it.

## Loading an unpacked extension

`/jobwise:add-extension` runs `browser config --extension <path>`, where `<path>` is
`bundled` for the built-in Job Autofill India extension (`integrations/extension/`):

1. It looks for `manifest.json` (Manifest V3) in `<path>` or `<path>/dist`.
2. It copies that folder to `<state>/extension/<slug>/` (re-running refreshes the copy).
   Chromium derives an unpacked extension's ID from its folder path, so the stable copy
   keeps the same ID and the extension's `chrome.storage` data survives rebuilds or a
   moved source folder.
3. It adds `--disable-extensions-except` and `--load-extension` for the copy and saves
   `extension_path` in `config.json`.

### Why branded Chrome ignores `--load-extension`

Since Chrome 137, branded Google Chrome builds (Stable, Beta, Dev and Canary) ignore the
`--load-extension` command-line switch, as a defence against malware that side-loads
extensions. Chromium builds, including the one Playwright installs, still honour it.
That is why the default backend uses `channel: "chromium"`.

### Fallback: Chrome DevTools MCP

If you must use branded Chrome with an extension, the Chrome DevTools MCP server
(`chrome-devtools-mcp`) can install unpacked extensions with its `install_extension`
tool. That tool category is off by default: start the server with
`--categoryExtensions`, and add `--filesystemRoot=<state>/extension` so it may read the
stable copy. See "Debug Chrome extensions with AI agents" on developer.chrome.com.
It is a separate MCP server that Jobwise's guard does not cover. If you use it, approve every action by hand and keep the final submit to
yourself, as described in `references/safety.md`.

## Safety

The plugin's hooks (`hooks/hooks.json`) cover every `jobwise-browser` tool, and the
tools of any other MCP server whose name contains browser, chrome, playwright or
puppeteer:

- A PreToolUse guard asks you before clicks that look like submit, apply, send, confirm
  or next (also with hidden characters, fullwidth or look-alike letters, or labels it
  cannot read), before Enter, key combinations and typed line breaks, ID fields, consent
  checkboxes, file uploads, dialogs, drags, page scripts, and
  navigation to non-web or submit-like URLs. It fails closed. It refuses outright to
  type into password, OTP, PIN, CVV or card-number fields: you type those.
- A PostToolUse hook writes an audit event for every browser action except read-only
  ones; navigation is recorded as host and path only.

The generated `playwright.json` keeps `allowUnrestrictedFileAccess` false, so the
browser cannot open `file://` pages or files outside the workspace roots.

The guard never grants permissions. You may allow the `jobwise-browser` server in
Claude Code's permission settings to avoid prompts for snapshots and typing; the guard
still asks for the risky actions. `JOBWISE_GUARD=off` disables the guard and prints a
warning on every browser call. Use it only for debugging.

The hooks run through `hooks/run-python.mjs` in exec form (`"command": "node"`), so no
shell is involved on Windows, macOS or Linux. It tries `JOBWISE_PYTHON`, then `py -3`,
`python`, `python3` on Windows, or `python3`, `python` elsewhere. Python runs from the
plugin root (never your project folder) with `NoDefaultCurrentDirectoryInExePath=1`, so
a `python.exe` planted in a project is not used.
