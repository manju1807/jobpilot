# Troubleshooting

Start with `/jobwise:doctor`. It checks Python, uv, Node.js and npx, the workspace,
database migrations, config, caps, the extension and the browser config, and prints a
fix for each problem.

## CLI exit codes

Every command accepts `--json` and returns `{"ok": bool, "data": ..., "error": str|null}`.

| Code | Meaning | What to do |
|---|---|---|
| 0 | ok | |
| 1 | usage | A flag, date or value is wrong. Run the command with `--help` |
| 2 | validation | Read `error`: unknown id, duplicate, fit gate, bad file, cap reached |
| 3 | missing dependency | Install the named package (`pip install openpyxl`) or install uv |
| 4 | not initialised | Run `/jobwise:setup`, or `python scripts/jobwise.py init` |
| 5 | locked file | Close the file (often the tracker in Excel) or wait for the other process |

Set `JOBWISE_DEBUG=1` to see the Python traceback behind an `internal error` message.

## Plugin and skills

**The `/jobwise:` skills do not appear.** Run `/reload-plugins` or start a new session.
Check the **Installed** and **Errors** tabs in `/plugin`. If you load a local clone,
pass the folder that contains `.claude-plugin/plugin.json` to `--plugin-dir`.

**`/jobwise:setup` or `/jobwise:doctor` does nothing when I describe it.** These two
skills are user-only. Type the slash command yourself.

**`python` is not found.** On Windows, use the launcher `py -3`. On macOS and Linux, use
`python3`. Jobwise needs Python 3.10 or newer. The hooks try `JOBWISE_PYTHON` first, so
you can set it to the full path of the interpreter you want.

## Optional dependencies

**`missing optional dependency openpyxl` (exit 3).** xlsx needs `openpyxl`, PDF needs
`pdfminer.six` and docx needs `python-docx`. Install the package with
`python -m pip install <package>`, or install uv and Jobwise runs the command with
`uv run --with <package>` for you. CSV export and import work without either.

**uv is installed but not found.** Jobwise looks for `uv` on `PATH` and for
`python -m uv`. If you installed it with pip, check `python -m uv --version`.

## Windows

**`pytest.exe` (or another `.exe` from pip) is blocked.** Windows Application Control or
Smart App Control can block console-script launchers. Run modules instead:
`python -m pytest`, `python -m uv`, `python -m pip`.

**The tracker export says the file is locked (exit 5).** Excel has the file open.
Jobwise saved a copy named `<name> (updated <timestamp>).xlsx` next to it. Close Excel
and export again.

**Paths with spaces fail.** Quote them: `--workspace "C:\Job Search\Jobwise"`.

## Workspace and database

**Commands use the wrong workspace.** The workspace is resolved from `--workspace`, then
`JOBWISE_HOME`, then `workspace` in `~/.jobwise/config.json`, then `~/Jobwise`. Run
`python scripts/jobwise.py status` to see which one is in use.

**`database is locked` (exit 5).** Another Jobwise command or a database viewer has the
database open. Close it and retry.

**After an update, doctor reports pending migrations.** Run `init` again. It is safe to
re-run and applies the new migrations.

## Browser

**The browser does not start.** Check `node --version` (18 or newer) and `npx --version`.
Install the browser that `@playwright/mcp` expects once:
`npx -y @playwright/mcp@0.0.87 install-browser chromium` (a plain
`npx playwright install chromium` may fetch a different build). On Linux, also run
`npx playwright install-deps chromium` for the system libraries. Then reconnect
`jobwise-browser` with `/mcp`.

**Windows: "spawn UNKNOWN" or "An Application Control policy has blocked this file".**
Smart App Control (or a company Application Control policy) blocks Playwright's
unsigned Chromium. Switch to the signed Google Chrome you already have:
`python scripts/jobwise.py browser config --backend chrome`, then reconnect with
`/mcp`. Branded Chrome cannot load unpacked extensions, so autofill-extension loading
needs a machine where the default backend runs.

**The autofill extension does not load.** Run `/jobwise:add-extension`: it loads the
built-in Job Autofill India extension, no download needed. Use the default `playwright`
backend: branded Google Chrome ignores `--load-extension` since Chrome 137. Run
`python scripts/jobwise.py browser status` and check that the extension copy exists in
`~/.jobwise/extension/`. Restart Claude Code or reconnect `/mcp` after
`browser config`.

**I am signed out of a job site.** Sign in again by hand in the `jobwise-browser`
window. Jobwise never types passwords or one-time codes, so the apply skills stop and
hand over on any login, CAPTCHA or expired-session page.

**Claude Code asks me before every click.** The guard asks before clicks that look like
submit, apply, next or confirm, and before Enter key presses, uploads and page scripts.
This is intended. For low-risk tools such as snapshots and typing, you can allow the
`jobwise-browser` server in your Claude Code permission settings; the guard still asks
for the risky ones.

**The guard blocks every browser call.** The hook could not run Python, and it fails
closed. Make sure Python 3.10+ is on `PATH` (or set `JOBWISE_PYTHON`) and that Node.js
can run `hooks/run-python.mjs`. `JOBWISE_GUARD=off` disables the guard for debugging
only; it prints a warning on every call.

## Applications and tracking

**`app add` refuses because of the fit threshold.** The job's fit band is below
`fit_threshold` (default 4.0). Give your reason with `--override-reason`; it is stored on
the application. Change the threshold with `config set fit_threshold <value>`.

**`caps check` exits 2.** You reached today's assisted-application cap for that board.
The cap resets the next local day. Change it with
`config set daily_caps '{"naukri":10,"linkedin":5,"ats":15}'`.

**Importing my old tracker skipped rows.** `app import` reports `skipped_rows` with the
reason for each. The xlsx layout is the one `app export` writes (columns #, Date Applied,
Company, Role, Exp Asked (yrs), Location, Salary, Apply Via, Status, Follow-up Date,
Response / Notes, Job ID, Link). Importing the same file twice changes nothing.

## Still stuck?

Open an issue with the bug template. Include the `doctor --json` output and the failing
command with `--json`, and remove personal data first. Never attach your workspace,
database, resumes or browser profile.
