---
name: doctor
description: Checks a JobPilot installation - Python, uv, Node.js and npx, the workspace folder, database migrations, config and daily caps, the autofill extension path and the browser config - and explains how to fix each problem. Use when the user runs /jobpilot:doctor, when a JobPilot command fails unexpectedly, or after installing or moving JobPilot.
disable-model-invocation: true
---

# JobPilot doctor

Diagnose the installation and explain fixes. Doctor only reads; it changes nothing
on its own.

## Run the checks

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py" doctor --json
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
| `node`, `npx` | the `jobpilot-browser` only | Install Node.js 18+ |
| `workspace` | everything | Run /jobpilot:setup |
| `database` | everything | Run `init` (also applies pending migrations) |
| `config`, `caps` | settings and daily caps | `config set <key> <value>` |
| `extension` | autofill extension (optional) | Run /jobpilot:add-extension |
| `browser` | browser config (optional) | Created on first browser start |

## Fixing

Offer to run a fix only when it is a JobPilot command, such as `init` or
`config set ...`, and run it only after the user says yes. Installing Python, uv or
Node.js is the user's job: give them the command or link instead of running an
installer yourself.

After a fix, run `doctor --json` again and confirm the check now passes.

Follow `${CLAUDE_PLUGIN_ROOT}/references/safety.md`: never ask for or handle passwords,
and never delete data while troubleshooting. `delete-all` is only for an explicit user
request.
