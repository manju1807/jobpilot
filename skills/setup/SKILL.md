---
name: setup
description: Guides a first-time Jobwise user through setup - choosing the local workspace folder and region, creating the database and config, and pointing to the optional profile, extension and browser steps. Use when the user runs /jobwise:setup, installs Jobwise for the first time, or wants to move the workspace or change region.
disable-model-invocation: true
---

# Jobwise setup

Walk the user through a first run, one step at a time. Ask before each step that
writes anything, and keep messages short.

All commands use the Jobwise CLI:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" <command> --json
```

If `python` is not found, try `python3` (macOS and Linux) or `py -3` (Windows).
Jobwise needs Python 3.10 or newer. If neither works, stop and tell the user to install
Python 3.10+ from python.org, then run /jobwise:setup again.

Follow `${CLAUDE_PLUGIN_ROOT}/references/safety.md` throughout.

## Step 1 - Check what already exists

Run `status --json`.

- Exit code 4 (`not initialised`): this is a first run. Continue with step 2.
- Exit code 0: Jobwise is already set up. Show the workspace path and counts, and ask
  whether the user wants to change the workspace or region, or just run
  /jobwise:doctor. Do not re-run `init` unless they want a change.

## Step 2 - Choose the workspace folder

The workspace holds the user's own data: the SQLite database, profile, resumes,
tracker exports and the audit log. It is never committed anywhere.

The folder chosen at install time is: `${user_config.workspace_dir}`

- If that value is a real folder path, offer it as the default.
- If it is empty or still shows the literal placeholder, offer `~/Jobwise`.

Ask the user to confirm the folder or give another one. Suggest a folder outside any git
repository and outside cloud-synced folders unless they want sync.

## Step 3 - Initialise

Run, with the confirmed folder:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" init --workspace "<folder>" --json
```

`init` is safe to run again. It creates the workspace folders, the state dir
(`~/.jobwise`, or `JOBWISE_STATE`) with `config.json` defaults, and the database, and it
records the workspace in `config.json` so later commands find it without flags.

Report the `workspace`, `state_dir` and `schema_version` from the result.

## Step 4 - Region and currency

Ask where the user is job-hunting:

- **India**: run `config set region india` and `config set currency INR`. Jobwise then
  uses CTC in LPA, notice periods and Indian boards such as Naukri.
- **Elsewhere**: keep `region` as `global` and set the currency the user is paid in,
  e.g. `config set currency EUR` (a 3-letter ISO code).

Optionally show the other defaults with `config get` and explain them briefly:

- `fit_threshold` (4.0): applications below this fit band need a stated override reason.
- `apply_mode` (`plan`): Jobwise plans and drafts; `assist` lets it fill forms in the
  browser. In both modes the user always clicks the final submit.
- `daily_caps`: per-board limits on assisted applications per day.

Change one only if the user asks, with `config set <key> <value>`.

## Step 5 - Optional next steps

Each of these is optional and has its own skill. Mention them; do not run them from here.

1. **Your existing data** - run /jobwise:import to load a resume, an extension
   backup, a tracker spreadsheet or a list of job links in one go, or /jobwise:profile
   to build the profile from a resume. Most other skills work better after this.
2. **Autofill extension** - Jobwise ships Job Autofill India built in; run
   /jobwise:add-extension to load it into the Jobwise browser (or the user's own
   unpacked extension, if they have one).
3. **Browser** - the `jobwise-browser` (Playwright) needs Node.js 18+. It opens a
   persistent browser profile; the user signs in to job sites by hand, once. Jobwise
   never types passwords. Install its browser once with
   `npx -y @playwright/mcp@0.0.87 install-browser chromium` (about 170 MB; ask first).
   On Windows with Smart App Control or another Application Control policy, that
   unsigned Chromium is blocked ("spawn UNKNOWN" or "An Application Control policy has
   blocked this file"). Then use the signed, installed Google Chrome instead:
   `browser config --backend chrome` and reconnect with `/mcp`. Chrome cannot load an
   unpacked extension, so /jobwise:add-extension needs the default backend.

## Step 6 - Check the installation

Run `doctor --json` and summarise: list any `fail` or `warn` checks with their `fix`
text. `skip` checks are optional features that are not configured yet.

Pay attention to `readers`: without it Jobwise cannot read PDF or DOCX resumes, which
is the first thing /jobwise:import needs. If it warns, give its `fix` before anything
else and offer to run doctor again once the user has installed it. `tex` is optional:
without it, resume PDFs come from Overleaf or the DOCX (/jobwise:resume-builder).

Mention `config set session_note false --json` if the user does not want the one-line
"what is due" note at the start of each session.

Finish by telling the user where their data lives, that `export` and `delete-all` are
always available, and suggest /jobwise:import as the next step. Mention /jobwise:help
for the list of skills and /jobwise:next for a recommendation at any time.
