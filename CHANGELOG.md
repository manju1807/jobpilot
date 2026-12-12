# Changelog

All notable changes to Jobwise (formerly JobPilot) are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Autopilot mode (`/jobwise:autopilot`, config `run_mode` safe | autopilot; safe stays
  the default and existing workspaces keep it). A short interview finalises the
  criteria (`autopilot setup`); each run finds, triages and tailors, proposes a batch
  (`autopilot propose`) and asks for one approval (`autopilot approve`), then fills and
  submits each item on the company's own portal with the Job Autofill extension
  (Ctrl+Shift+F) and records it in the tracker (`autopilot start` / `done`). Submitted
  items are logged as applied; parked and failed ones as To apply with the reason.
  LinkedIn Easy Apply and Naukri Apply items are submitted too when the user names those
  boards in the criteria (`autopilot setup --board`) after a warning about their terms,
  and signs in themselves; the guard skips prompts only on the item's own job page.
  Other job boards never are. Fit
  threshold (no overrides), low scam risk and the daily cap per board still gate every
  job. For Autopilot batches each board's cap is the higher of `daily_caps` and the new
  `autopilot_caps` (default 40 company portals, 25 Naukri, 15 LinkedIn); the default
  batch size is 20 (at most 50).
- `/jobwise:linkedin-apply` and `/jobwise:naukri-apply` now open the board's sign-in page
  in the jobwise-browser by default, wait for the user to sign in, then fill each
  application (the user still submits outside Autopilot). The hand-off kit and plan stay
  as the no-browser fallback.
- `doctor` checks that the jobwise-browser's pinned `@playwright/mcp` package and its
  Chromium build are installed (`playwright`, `chromium`), probed through Node
  (`integrations/browser/probe.mjs`), and notes a Claude Code playwright plugin if one is
  installed.
- `/jobwise:company-contacts` and the `leads` command group: a daily finder that saves
  only company-published hiring role addresses (careers@, jobs@, hr@ on the company's
  own domain, each with its source page) plus company details, skips anything saved by
  earlier runs (`leads add` reports added, duplicate and rejected per record), exports
  only the new records to CSV or xlsx (`leads export`), and drafts one personalised
  templated email per company (`leads draft`: at most 50 a day, an opt-out line on
  every message, opt-out and bounce suppression, 90-day cooldown). Jobwise never sends;
  each send needs the user's yes. Migration `003_company_contacts.sql` is additive.
- Migration `002_autopilot.sql` adds the `autopilot_batches` and `autopilot_items`
  tables; it is additive and runs automatically on the next command.

- `/jobwise:help`: every skill grouped by stage, the actions you can ask for in plain
  words (status, export, delete-all, settings, browser backend, audit log), and details
  on one skill with `/jobwise:help <skill>`.
- `/jobwise:next`: reads the workspace and recommends one next step by a fixed rule
  order, plus up to two other things that are due. Read-only.
- `/jobwise:import`: one entry point for existing data (resume, extension backup,
  tracker spreadsheet, a list of job links or a CSV of jobs), with a preview and an
  explicit yes before each write.
- `job import <file>`: bulk job intake from a text file of URLs or a CSV with `url`,
  `jd_file`, `company`, `title`, `location`, `salary`, `posted` and `source` columns.
  `--dry-run` shows the plan, `--fetch` fetches URL-only rows one request each, and
  `--limit` caps a run at 25 rows by default (100 at most). LinkedIn (including
  `lnkd.in` links) and Naukri pages are never fetched, also not through a redirect.
  A `jd_file` must stay inside the CSV's folder, an unknown `source` falls back to
  the one guessed from the URL, and a failing row is reported without stopping the
  batch.
- `docs/user-guide.md`: the end-to-end flow with a diagram, a daily and weekly routine
  and an FAQ.
- `docs/cli-reference.md`, generated from the CLI by `scripts/gen_cli_reference.py`; a
  test fails while it is out of date.

- Built-in resume template (`templates/resume/`): a one-page, ATS-safe LaTeX design
  with fictional sample data, resume data in `schemas/resume-data.schema.json`, and a
  renderer to LaTeX, Markdown, DOCX and PDF (with a local TeX engine; otherwise the
  user uploads the .tex to Overleaf). New verbs `resume template [--from-profile]`,
  `resume render <data.json> [--format] [--register]` and `resume use <id>|--clear`.
- `/jobwise:resume-builder`: builds the user's resume on the template, renders it, and
  sets one fixed resume for every application (`resume_mode` = `fixed`,
  `fixed_resume_id`) or per-job tailoring. Tailor and the apply skills respect it.
- `/jobwise:cover-letter`: a cover letter or short "why this role" answer from verified
  facts, checked with `resume tailor-check` and saved under `<workspace>/letters/`.
- `job triage`: scam-check and fit-score every unchecked open job in one run, ranked.
- `watch add|list|remove|run`: a watchlist of public Greenhouse, Lever and Ashby boards.
- `report dashboard`: one offline HTML page (no scripts, no network) with the funnel,
  channels, what is due and the best open jobs.
- `app export --ics`: follow-ups and upcoming interviews as an iCalendar file.
- `backup create|list|restore`, and an automatic database backup before `job import`,
  `job dedup`, `app import` and `profile import-*` (newest 10 kept).
- A SessionStart hook prints one read-only line on what is due (interviews, follow-ups,
  unscored jobs, watched boards); turn it off with `config set session_note false`.
- `/jobwise:track` can check Gmail for replies read-only and propose status changes.
- `doctor` checks PDF/DOCX/XLSX reading support and an optional TeX engine.
- A secrets guard (PreToolUse on Read, Edit, Write, Grep, Glob, Bash and PowerShell)
  denies reading or writing secret files (`.env` and `.env.*` except examples, private
  keys, credential JSON, `.npmrc`, `.netrc`, `.ssh/`, browser cookie and password
  stores) and dumping or printing secret environment variables. It never blocks when it
  cannot run.

### Security

- Browser guard: during an approved Autopilot batch, prompts for exact submit-flow
  click labels, non-sensitive checkbox and radio answers, the item's pinned resume
  upload and the autofill shortcut are skipped only on the current item's company
  portal (never a job board, read from the browser's page header, never page content),
  and audited as `guard` `autopilot`. Password, code and card fields stay denied;
  Enter, page scripts, dialogs, payment, sign-up, messaging and cookie actions still ask.
- Autopilot approval is bound to the user's typed "yes, apply batch N" through a new
  UserPromptSubmit hook; the secrets guard denies Claude's file and shell tools access
  to the approval and session files.
- The browser guard now denies, instead of asking, typing into password, passcode, OTP,
  PIN, CVV, card-number and security-code fields. The plugin never loads site passwords
  from `.env` or the environment; the user signs in by hand.

### Changed

- `/jobwise:setup` now points to `/jobwise:import`, `/jobwise:help` and `/jobwise:next`
  as next steps, and `/jobwise:job-intake` hands files of many jobs to
  `/jobwise:import`.
- The README quick start covers the whole flow, from setup to tracking.

## [0.3.1] - 2026-12-11

### Changed

- `doctor` warns when the loaded copy of the built-in extension is older than the one
  the plugin ships, and its hints point to the built-in extension.
- Docs cover the built-in extension everywhere: install steps, integrations, privacy
  (what the extension stores in the browser profile), the security threat model,
  troubleshooting, architecture and contributing. A browser-safety eval case covers
  `/jobwise:add-extension` with no folder.

### Fixed

- `docs/installation.md` used `npx playwright install chromium`, which may fetch a
  different Chromium build than the pinned `@playwright/mcp` expects.

## [0.3.0] - 2026-12-11

### Added

- **Built-in autofill extension.** Jobwise now ships the built
  [Job Autofill India](https://github.com/manju1807/job-autofill-india) 2.0.0 extension
  (MIT) in `integrations/extension/job-autofill-india/`. `/jobwise:add-extension` loads
  it by default with `browser config --extension bundled`: no download or build. Your own
  unpacked extension still works by giving its folder.
- `browser status` shows the loaded extension's version next to the bundled version, so
  you can tell when to refresh after a plugin update.

## [0.2.0] - 2026-12-11

### Changed

- **Renamed JobPilot to Jobwise.** This is a breaking change:
  - Plugin `jobwise`, so skills are `/jobwise:<skill>` and agents `jobwise:<agent>`.
  - Repository and marketplace `jobwise-kit`: install with
    `/plugin marketplace add manju1807/jobwise-kit` and
    `/plugin install jobwise@jobwise-kit`.
  - CLI `scripts/jobwise.py` and Python package `jobwise`.
  - Browser server `jobwise-browser`.
  - Environment variables `JOBWISE_*` (for example `JOBWISE_HOME`, `JOBWISE_STATE`,
    `JOBWISE_GUARD`).
  - Default folders `~/Jobwise` (workspace) and `~/.jobwise` (state), and the
    workspace marker `.jobwise-workspace`.

### Upgrading from 0.1.x

Uninstall `jobpilot@jobpilot`, then install `jobwise@jobwise-kit`. To keep your data,
move `~/JobPilot` to `~/Jobwise` and `~/.jobpilot` to `~/.jobwise`, rename
`.jobpilot-workspace` inside the workspace to `.jobwise-workspace`, and rename any
`JOBPILOT_*` variables to `JOBWISE_*`. Then run `python scripts/jobwise.py doctor`.
After moving the state folder, run `browser config` once to rewrite the browser
profile path in `playwright.json`.

## [0.1.1] - 2026-12-11

### Security

- **Extension import:** `browser config --extension` refuses a symlinked extension
  folder again. The path was resolved before the link check, so a symlink was followed
  and its target copied.
- **Extension import on Windows:** directory junctions are refused on Python 3.10 and
  3.11 too; `Path.is_junction()` only exists from 3.12.

### Fixed

- Guard script tests keep `SYSTEMROOT`, which Windows Python needs to start.

## [0.1.0] - 2026-12-11

First public release.

### Added

- **Plugin:** Claude Code plugin manifest and a single-plugin marketplace
  (`/plugin install jobpilot@jobpilot`), with a `workspace_dir` install option.
- **Skills (20):** setup, doctor, profile, resume-review, tailor, job-intake, job-fit,
  scam-check, company-research, naukri-apply, linkedin-apply, ats-apply, add-extension,
  track, weekly-review, job-search, outreach, interview, upskill-gap and salary.
- **Agents (7):** job-market-researcher, job-fit-analyst, company-intelligence-analyst,
  resume-specialist, outreach-specialist, interview-coach and career-strategist. They are
  read-only and return a validated JSON envelope.
- **CLI:** stdlib-only Python 3.10+ `jobpilot` CLI with `--json` output and stable exit
  codes. Groups: config, audit, envelope, profile, resume, job, caps, browser, app,
  report, contact, interview, offer, plus init, doctor, status, export and delete-all.
- **Data:** local SQLite workspace with provenance on every profile fact, an audit log,
  `export` and `delete-all`.
- **Scoring:** 100-point resume score with an ATS parse gate, JD match with synonyms and
  a stuffing guard, job-fit score, band and confidence, and rule-based scam signals.
- **Jobs:** intake from pasted text, one URL, or public Greenhouse, Lever and Ashby
  feeds, with deduplication and freshness.
- **Tracker:** applications with follow-ups, xlsx and csv export and import in the
  tracker layout, idempotent re-import, and a weekly report.
- **India module:** Naukri board notes, CTC in LPA, notice periods and an in-hand
  estimate under the new tax regime (an estimate, not tax advice).
- **Browser:** optional `jobpilot-browser` (pinned Playwright MCP, visible Chromium,
  persistent profile) and loading of the user's own unpacked autofill extension.
- **Safety:** PreToolUse guard that asks before submit-like clicks, Enter, uploads,
  dialogs and page scripts, and fails closed; PostToolUse audit; daily caps; fit gate
  with a stored override reason; untrusted-content wrapping.
- **Evals:** skill-creator suites in `skill-evals/` with adversarial pages and scam,
  injection and fabrication fixtures, and native `claude plugin eval` cases in `evals/`
  for the highest-risk behaviours.
- **Docs and CI:** README, installation, integrations, privacy and troubleshooting
  guides; CONTRIBUTING, SECURITY and NOTICE; GitHub Actions for pytest on Linux, Windows
  and macOS (Python 3.10 and 3.13), Node tests, plugin validation and a gitleaks scan.

[Unreleased]: https://github.com/manju1807/jobwise-kit/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/manju1807/jobwise-kit/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/manju1807/jobwise-kit/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/manju1807/jobwise-kit/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/manju1807/jobwise-kit/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/manju1807/jobwise-kit/releases/tag/v0.1.0
