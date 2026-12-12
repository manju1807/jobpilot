---
name: doctor
description: Checks a Jobwise installation - Python, uv, Node.js and npx, the workspace folder, database migrations, config and daily caps, the autofill extension path, the browser config and whether the browser's Playwright MCP and Chromium are installed - and explains how to fix each problem. Use when the user runs /jobwise:doctor, when a Jobwise command fails unexpectedly, or after installing or moving Jobwise.
disable-model-invocation: true
---

# Jobwise doctor

Diagnose the installation and explain fixes. Doctor only reads; it changes nothing
on its own.

## Run the checks

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" doctor --json
```

If `python` is not found, try `python3` (macOS and Linux) or `py -3` (Windows). If no
Python 3.10+ is available, that is the first problem to fix: tell the user to install
Python 3.10 or newer from python.org.

The result is `{"ok": true, "data": {"healthy": bool, "summary": {...}, "checks": [...]}}`.
Each check has `name`, `status` (`ok`, `warn`, `fail` or `skip`), `detail` and `fix`.

## Report

1. Start with one line: healthy or not, plus the summary counts.
2. List every `fail` first, then every `warn`, each with its `detail` and `fix`.
3. Mention `skip` checks in one line as optional features not configured yet
   (for example the autofill extension or the browser config).
4. Do not list `ok` checks one by one unless the user asks.

## What the checks mean

| Check | Needed for | Typical fix |
|---|---|---|
| `python` | everything | Install Python 3.10+ |
| `uv` | optional xlsx, PDF and docx support | `pip install uv` |
| `node`, `npx` | the `jobwise-browser` only | Install Node.js 18+ |
| `playwright`, `chromium` | the `jobwise-browser`: the pinned `@playwright/mcp` package and its Chromium build | The `npx ...` command in `fix` (needs internet) |
| `workspace` | everything | Run /jobwise:setup |
| `database` | everything | Run `init` (also applies pending migrations) |
| `config`, `caps` | settings and daily caps | `config set <key> <value>` |
| `extension` | autofill extension (optional) | Run /jobwise:add-extension |
| `browser` | browser config (optional) | Created on first browser start |

If `playwright` is `skip` because of the Microsoft Store Python, run the probe it names
yourself (`node ".../integrations/browser/probe.mjs"`) and report from its JSON: `cached`
null means the package is not downloaded; `chromium_installed` without `chromium_wanted`
means Chromium must be installed with the `playwright` version it reports.

## Fixing

Offer to run a fix only when it is a Jobwise command, such as `init` or
`config set ...`, and run it only after the user says yes. Installing Python, uv or
Node.js is the user's job: give them the command or link instead of running an
installer yourself.

After a fix, run `doctor --json` again and confirm the check now passes.

Follow `${CLAUDE_PLUGIN_ROOT}/references/safety.md`: never ask for or handle passwords,
and never delete data while troubleshooting. `delete-all` is only for an explicit user
request.
