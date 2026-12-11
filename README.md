# JobPilot

[![CI](https://github.com/manju1807/jobpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/manju1807/jobpilot/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757.svg)](https://code.claude.com/docs/en/plugins)

**A local-first, human-approved job-search copilot for Claude Code.**

JobPilot is an open-source [Claude Code](https://code.claude.com) plugin that helps you
through a whole job search. It reviews your resume, saves and scores jobs, flags scams,
drafts outreach, fills application forms in a visible browser, tracks every application
and runs a weekly review.

> **JobPilot never submits anything on its own.** It is a copilot, not a bot. It
> researches, scores, drafts and fills. You make every consequential decision, and you
> click every final submit. Messages stay drafts until you send them yourself.

- **Local-first.** Your data stays in a folder on your machine. There is no server, no
  account and no telemetry.
- **No fabrication.** Every profile fact carries its provenance. Tailoring and screening
  answers use only facts you confirmed or that came from your resume.
- **Deterministic scoring.** Resume, job-fit and scam scores come from Python code with
  published weights. Claude explains the results and drafts text.
- **Global core, regional modules.** India is the first regional module (Naukri, CTC in
  LPA, notice periods, in-hand estimates).

## Contents

- [Features](#features)
- [Install](#install)
- [Quick start](#quick-start)
- [Browser and autofill extension](#browser-and-autofill-extension)
- [Where your data lives](#where-your-data-lives)
- [Privacy](#privacy)
- [Terms of service: LinkedIn and Naukri](#terms-of-service-linkedin-and-naukri)
- [Architecture](#architecture)
- [Contributing](#contributing)
- [License and disclaimer](#license-and-disclaimer)

## Features

There are 20 skills, grouped here by stage of the job search. Run each one as
`/jobpilot:<name>`. Skills marked *user-only* run only when you type them.

**Get started**

| Skill | What it does |
|---|---|
| `/jobpilot:setup` | First run (*user-only*): chooses the workspace folder and region, creates the database and points to the optional steps |
| `/jobpilot:doctor` | Health check (*user-only*): Python, uv, Node.js, workspace, migrations, browser, extension and caps, each with a fix |

**Profile and resume**

| Skill | What it does |
|---|---|
| `/jobpilot:profile` | Builds a verified profile from your resume or extension backup, audits missing, conflicting and stale facts, confirms facts, and drafts Naukri and LinkedIn profile edits |
| `/jobpilot:resume-review` | 100-point tech-resume score, what an ATS sees, and the top 5 fixes |
| `/jobpilot:tailor` | Job-specific change set as a diff. The original stays untouched and a fabrication check blocks unsupported claims |

**Find and judge jobs**

| Skill | What it does |
|---|---|
| `/jobpilot:job-intake` | Saves a job from pasted text, one URL or a public Greenhouse, Lever or Ashby board, analyses the JD, and checks duplicates and freshness |
| `/jobpilot:job-fit` | Fit score 0–100, band 1–5 and confidence 0–1, gated at your fit threshold with a logged override |
| `/jobpilot:scam-check` | Fee requests, chat-only recruiters, fake offers and similar signals, as low, medium or high risk with reasons |
| `/jobpilot:company-research` | Employer credibility and hiring signals, with verified facts kept apart from assumptions |
| `/jobpilot:job-search` | Orchestrator: runs specialist agents in parallel, merges their results, asks for your approval and then saves |

**Apply (you submit)**

| Skill | What it does |
|---|---|
| `/jobpilot:naukri-apply` | Plans Naukri applications (default) or fills the form in assist mode, then stops before submit |
| `/jobpilot:linkedin-apply` | Builds a hand-off kit by default. Assisted Easy Apply is opt-in, per job |
| `/jobpilot:ats-apply` | Fills Greenhouse, Lever, Ashby and Workday forms, then stops before submit |
| `/jobpilot:add-extension` | Loads your own unpacked autofill extension into the JobPilot browser and syncs your profile into it (*user-only*) |

**Track and improve**

| Skill | What it does |
|---|---|
| `/jobpilot:track` | Logs applications, updates statuses, lists due follow-ups, and exports or imports an Excel or CSV tracker |
| `/jobpilot:weekly-review` | Funnel by channel, response rate and experiments for next week. The north star is qualified interviews per week |
| `/jobpilot:upskill-gap` | Finds the requirements you most often miss and turns them into a 2–6 week learning plan |

**Network, interview and offer**

| Skill | What it does |
|---|---|
| `/jobpilot:outreach` | Drafts referral, recruiter, follow-up and thank-you messages, and logs contacts. Drafts only |
| `/jobpilot:interview` | Job-specific prep, mock interviews, debriefs and follow-ups. It refuses to help during a live interview |
| `/jobpilot:salary` | Compensation research, offer comparison (including India CTC to in-hand) and negotiation prep |

## Install

**Requirements**

| Need | Version | For |
|---|---|---|
| [Claude Code](https://code.claude.com) | recent | everything |
| Python | 3.10 or newer | everything (the CLI uses only the standard library) |
| [uv](https://docs.astral.sh/uv/) | optional | xlsx, PDF and docx support, installed on demand |
| Node.js with `npx` | 18 or newer (20+ recommended) | the optional `jobpilot-browser` only |

Then, in Claude Code:

```
/plugin marketplace add manju1807/jobpilot
/plugin install jobpilot@jobpilot
```

The first command adds this repository as a marketplace. The second installs the
`jobpilot` plugin from the marketplace that is also named `jobpilot`. Restart Claude
Code or run `/reload-plugins` if the skills do not appear.

To try it from a local clone without a marketplace:

```
claude --plugin-dir /path/to/jobpilot
```

See [docs/installation.md](docs/installation.md) for per-OS notes, including Windows.

## Quick start

1. `/jobpilot:setup`: choose your workspace folder and region.
2. `/jobpilot:profile build path/to/resume.pdf`: extract your facts, then confirm them.
3. `/jobpilot:resume-review`: get your score and the top 5 fixes.
4. `/jobpilot:job-intake`: paste a job description or a job URL.
5. `/jobpilot:job-fit`: score the job against your profile.
6. `/jobpilot:track`: log the application once you have submitted it yourself.

Run `/jobpilot:doctor` whenever something looks wrong.

## Browser and autofill extension

The apply skills use **`jobpilot-browser`**, a [Playwright MCP](https://github.com/microsoft/playwright-mcp)
server that the plugin starts for you through `.mcp.json`. It is optional: the rest of
JobPilot works without it.

- The browser is always visible (`headless: false`). It keeps a persistent profile in
  `~/.jobpilot/browser-profile`.
- **You sign in to job sites yourself, once.** JobPilot never types or stores passwords
  and never solves CAPTCHAs or one-time codes.
- A PreToolUse hook asks you before any click that looks like submit, apply, send,
  confirm or next, and before Enter key presses, file uploads and page scripts. It fails
  closed. A PostToolUse hook writes every browser action to the audit log.
- `/jobpilot:add-extension` loads your own unpacked autofill extension (Manifest V3) into
  this browser. It copies the extension to a stable path, so the extension keeps its ID
  and stored data. This needs the default Chromium backend, because branded Google
  Chrome ignores `--load-extension`.

Details: [integrations/browser/README.md](integrations/browser/README.md) and
[docs/integrations.md](docs/integrations.md).

## Where your data lives

| What | Default | Override |
|---|---|---|
| Workspace: database, profile, resumes, jobs, tracker exports, reports, audit log | `~/JobPilot` | `JOBPILOT_HOME`, `--workspace`, or `/jobpilot:setup` |
| State: `config.json`, browser profile, extension copy, daily caps | `~/.jobpilot` | `JOBPILOT_STATE` |

Neither folder is ever committed or uploaded by JobPilot. Back them up like any other
personal documents.

## Privacy

- All data stays on your machine. JobPilot has **no telemetry** and no server.
- Claude Code sends what you share in a conversation, including resume and job text, to
  the model provider you use. That is how any Claude Code session works.
- Only public, professional information about recruiters and contacts is used. JobPilot
  rejects personal phone numbers and personal email addresses for contacts.
- Every write is logged to `audit_events` and `<workspace>/audit/audit.jsonl`.
- `export` copies everything to a folder you choose. `delete-all --yes` removes the
  workspace data after listing exactly what it will delete.

More: [docs/privacy.md](docs/privacy.md).

## Terms of service: LinkedIn and Naukri

**Using browser automation on LinkedIn or Naukri can break their terms and can get your
account restricted or banned.** LinkedIn's User Agreement (section 8.2, "Don'ts")
prohibits bots, scripts and other automated means to access the site or automate
activity on it. Naukri's terms restrict automated access and scraping, and make you
responsible for all activity on your account.

JobPilot keeps you in control. It defaults to a hand-off kit on LinkedIn and plan mode on
Naukri, keeps daily caps low, never scrapes in bulk and never submits for you. Even so,
any assisted fill on these sites is your choice and your risk. Read the current terms
before you use assist mode. This is not legal advice.

## Architecture

```
 you ── Claude Code ──────────────────────────────────────────────────────────┐
         │                                                                     │
         ├─ skills/  (20 workflows, /jobpilot:<name>)                          │
         │     └─ job-search ── starts ──> agents/ (7 read-only specialists)   │
         │                                   └─> JSON envelopes + proposed writes
         │                                                                     │
         ├─ scripts/jobpilot.py  (the only writer; stdlib Python CLI)          │
         │     ├─ scoring: resume-100, JD match, job fit, scam                 │
         │     ├─ tracker: SQLite <-> xlsx / csv                               │
         │     └─ workspace ~/JobPilot (SQLite + files) · state ~/.jobpilot     │
         │                                                                     │
         ├─ .mcp.json ── jobpilot-browser (Playwright MCP, visible Chromium)   │
         │                  ▲                                                  │
         └─ hooks/ ── PreToolUse guard (asks you before submit-like actions)   │
                     PostToolUse audit                                         │
                                                                               │
 you click the final submit <──────────────────────────────────────────────────┘
```

Safety has four layers: the workflow policy in every skill, minimal tool lists for
agents, the browser guard hook, and adversarial evals. No single layer is treated as a
guarantee. The full specification is in [docs/architecture.md](docs/architecture.md).

## Contributing

Contributions are welcome: new regions and job boards (as reference files), scoring
improvements, evals and documentation. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, test commands and skill-writing rules. Report security issues as
described in [SECURITY.md](SECURITY.md).

## License and disclaimer

JobPilot is released under the [MIT License](LICENSE). Credits for borrowed ideas are in
[NOTICE](NOTICE). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

JobPilot is provided as is, without warranty. It does not give legal, tax, immigration
or financial advice. Salary, tax and in-hand figures are estimates. Scam checks can miss
fraud and can flag genuine postings. You are responsible for what you submit, what you
send, and how you use third-party sites.
