# Jobwise

[![CI](https://github.com/manju1807/jobwise-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/manju1807/jobwise-kit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757.svg)](https://code.claude.com/docs/en/plugins)

**A local-first, human-approved job-search copilot for Claude Code.**

Jobwise is an open-source [Claude Code](https://code.claude.com) plugin that helps you
through a whole job search. It reviews your resume, saves and scores jobs, flags scams,
drafts outreach, fills application forms in a visible browser, tracks every application
and runs a weekly review.

> **Jobwise never submits anything on its own.** It is a copilot, not a bot. It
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

There are 25 skills, grouped here by stage of the job search. Run each one as
`/jobwise:<name>`. Skills marked *user-only* run only when you type them.
`/jobwise:help` lists them inside Claude Code, and `/jobwise:next` tells you what to do
now. The [user guide](docs/user-guide.md) walks through the whole flow.

**Get started**

| Skill | What it does |
|---|---|
| `/jobwise:setup` | First run (*user-only*): chooses the workspace folder and region, creates the database and points to the optional steps |
| `/jobwise:doctor` | Health check (*user-only*): Python, uv, Node.js, workspace, migrations, browser, extension and caps, each with a fix |
| `/jobwise:help` | Lists every skill by stage and the actions you can just ask for; `/jobwise:help <skill>` explains one |
| `/jobwise:next` | Reads your data and recommends the one next step, plus anything else that is due |
| `/jobwise:import` | Loads what you already have: resume, extension backup, tracker spreadsheet, a list of job links or a CSV of jobs, with a preview before each save |

**Profile and resume**

| Skill | What it does |
|---|---|
| `/jobwise:profile` | Builds a verified profile from your resume or extension backup, audits missing, conflicting and stale facts, confirms facts, and drafts Naukri and LinkedIn profile edits |
| `/jobwise:resume-review` | 100-point tech-resume score, what an ATS sees, and the top 5 fixes |
| `/jobwise:tailor` | Job-specific change set as a diff. The original stays untouched and a fabrication check blocks unsupported claims |
| `/jobwise:resume-builder` | Your resume on the built-in one-page, ATS-safe template, rendered to DOCX, Markdown, LaTeX and (with a TeX engine) PDF. Use one fixed resume for every application, or tailor per job |
| `/jobwise:cover-letter` | A short cover letter or "why this role" answer from verified facts only, checked for unsupported claims |

**Find and judge jobs**

| Skill | What it does |
|---|---|
| `/jobwise:job-intake` | Saves a job from pasted text, one URL or a public Greenhouse, Lever or Ashby board, analyses the JD, and checks duplicates and freshness |
| `/jobwise:job-fit` | Fit score 0–100, band 1–5 and confidence 0–1, gated at your fit threshold with a logged override |
| `/jobwise:scam-check` | Fee requests, chat-only recruiters, fake offers and similar signals, as low, medium or high risk with reasons |
| `/jobwise:company-research` | Employer credibility and hiring signals, with verified facts kept apart from assumptions |
| `/jobwise:job-search` | Orchestrator: runs specialist agents in parallel, merges their results, asks for your approval and then saves |

**Apply (you submit)**

| Skill | What it does |
|---|---|
| `/jobwise:naukri-apply` | Plans Naukri applications (default) or fills the form in assist mode, then stops before submit |
| `/jobwise:linkedin-apply` | Builds a hand-off kit by default. Assisted Easy Apply is opt-in, per job |
| `/jobwise:ats-apply` | Fills Greenhouse, Lever, Ashby and Workday forms, then stops before submit |
| `/jobwise:autopilot` | Autopilot mode (safe mode stays the default): one interview to set your criteria, then it finds, scores and tailors, shows each batch for **one** approval, and submits the listed applications on company portals (with the autofill extension) and through LinkedIn Easy Apply and Naukri Apply after you sign in, recording each in the tracker |
| `/jobwise:add-extension` | Loads the built-in Job Autofill India extension (or your own unpacked one) into the Jobwise browser and syncs your profile into it (*user-only*) |

**Track and improve**

| Skill | What it does |
|---|---|
| `/jobwise:track` | Logs applications, updates statuses, lists due follow-ups, exports or imports an Excel or CSV tracker, writes a calendar (.ics) file, and checks Gmail for replies read-only |
| `/jobwise:weekly-review` | Funnel by channel, response rate and experiments for next week. The north star is qualified interviews per week |
| `/jobwise:upskill-gap` | Finds the requirements you most often miss and turns them into a 2–6 week learning plan |

**Network, interview and offer**

| Skill | What it does |
|---|---|
| `/jobwise:outreach` | Drafts referral, recruiter, follow-up and thank-you messages, and logs contacts. Drafts only |
| `/jobwise:company-contacts` | Daily list of companies hiring your roles with the careers or HR addresses they publish themselves; skips everything found before, exports only the new records, and drafts personalised, capped emails you review and send |
| `/jobwise:interview` | Job-specific prep, mock interviews, debriefs and follow-ups. It refuses to help during a live interview |
| `/jobwise:salary` | Compensation research, offer comparison (including India CTC to in-hand) and negotiation prep |

## Install

### 1. Check the requirements

| Need | Version | For |
|---|---|---|
| [Claude Code](https://code.claude.com) | recent | everything |
| Python | 3.10 or newer, on `PATH` | everything (the CLI uses only the standard library) |
| [uv](https://docs.astral.sh/uv/) | optional | xlsx, PDF and docx support, installed on demand |
| Node.js with `npx` | 18 or newer (20+ recommended) | the optional `jobwise-browser` only |

```
python --version
node --version
```

On Windows, `python` must be the real interpreter, not the Microsoft Store alias.
[docs/installation.md](docs/installation.md) has per-OS notes.

### 2. Install the plugin

In Claude Code:

```
/plugin marketplace add manju1807/jobwise-kit
/plugin install jobwise@jobwise-kit
```

The first command adds this repository as a plugin marketplace named `jobwise-kit`. The
second installs the `jobwise` plugin from it. Run `/reload-plugins`, or restart Claude
Code, if the `/jobwise:` skills do not appear.

From a terminal, the same two steps are:

```
claude plugin marketplace add manju1807/jobwise-kit
claude plugin install jobwise@jobwise-kit
```

### 3. Set up your workspace

```
/jobwise:setup
/jobwise:doctor
```

`setup` creates your local workspace (default `~/Jobwise`) and asks for your region.
`doctor` checks Python, the database, optional dependencies and the browser, and prints
a fix for anything that fails.

### 4. Optional: the browser for assisted applications

Only the apply skills need it. Install the Chromium build that the bundled Playwright
MCP server expects, once (about 170 MB):

```
npx -y @playwright/mcp@0.0.87 install-browser chromium
```

Then load the built-in autofill extension (Job Autofill India) and reconnect
`jobwise-browser` with `/mcp`:

```
/jobwise:add-extension
```

If Windows Smart App Control or another
Application Control policy blocks that Chromium ("spawn UNKNOWN"), ask Claude to run
`browser config --backend chrome` to use your installed Google Chrome instead. Details
are in [docs/troubleshooting.md](docs/troubleshooting.md#browser).

### Update or uninstall

```
/plugin marketplace update jobwise-kit
/plugin update jobwise@jobwise-kit
/plugin uninstall jobwise@jobwise-kit
```

Uninstalling leaves your data in `~/Jobwise` and `~/.jobwise`. See
[docs/installation.md](docs/installation.md#6-update-and-uninstall) to remove it too.

### Run from a local clone

For development, or to try a branch:

```
git clone https://github.com/manju1807/jobwise-kit.git
claude --plugin-dir ./jobwise-kit
```

## Quick start

1. `/jobwise:setup`: choose your workspace folder and region.
2. `/jobwise:import path/to/resume.pdf`: load your resume (and any tracker or list of
   job links you already keep).
3. `/jobwise:profile confirm`: check the facts Jobwise extracted.
4. `/jobwise:resume-review`: get your score and the top 5 fixes.
5. `/jobwise:job-intake`: paste a job description or a job URL.
6. `/jobwise:scam-check` and `/jobwise:job-fit`: is it safe, and do you fit?
7. `/jobwise:tailor`, then the apply skill for the site. You click submit.
8. `/jobwise:track`: log the application and follow up when it is due.

Type `/jobwise:next` at the start of each session for what to do now, and
`/jobwise:doctor` whenever something looks wrong. The [user guide](docs/user-guide.md)
covers every step, a daily and weekly routine and an FAQ; the
[CLI reference](docs/cli-reference.md) lists every command.

## Browser and autofill extension

The apply skills use **`jobwise-browser`**, a [Playwright MCP](https://github.com/microsoft/playwright-mcp)
server that the plugin starts for you through `.mcp.json`. It is optional: the rest of
Jobwise works without it.

- The browser is always visible (`headless: false`). It keeps a persistent profile in
  `~/.jobwise/browser-profile`.
- **You sign in to job sites yourself, once.** Jobwise never types or stores passwords
  and never solves CAPTCHAs or one-time codes.
- A PreToolUse hook asks you before any click that looks like submit, apply, send,
  confirm or next, and before Enter key presses, file uploads and page scripts. It fails
  closed. A PostToolUse hook writes every browser action to the audit log.
- **Autofill built in.** Jobwise ships the
  [Job Autofill India](https://github.com/manju1807/job-autofill-india) extension
  (Manifest V3, MIT) ready to use: no download or build. `/jobwise:add-extension` loads
  it into this browser and syncs your profile and Q&A bank into it. It shows the
  extension's permissions (it needs access to every site, because application forms
  live on many sites) and asks before loading it. You can load your own unpacked
  extension instead by giving its folder.
- The extension is copied to a stable path, so it keeps its ID and stored data across
  updates. It needs the default Chromium backend, because branded Google Chrome ignores
  `--load-extension`.

Details: [integrations/browser/README.md](integrations/browser/README.md) and
[docs/integrations.md](docs/integrations.md).

## Where your data lives

| What | Default | Override |
|---|---|---|
| Workspace: database, profile, resumes, jobs, tracker exports, reports, audit log | `~/Jobwise` | `JOBWISE_HOME`, `--workspace`, or `/jobwise:setup` |
| State: `config.json`, browser profile, extension copy, daily caps | `~/.jobwise` | `JOBWISE_STATE` |

Neither folder is ever committed or uploaded by Jobwise. Back them up like any other
personal documents.

## Privacy

- All data stays on your machine. Jobwise has **no telemetry** and no server.
- Claude Code sends what you share in a conversation, including resume and job text, to
  the model provider you use. That is how any Claude Code session works.
- Only public, professional information about recruiters and contacts is used. Jobwise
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

Jobwise keeps you in control. It defaults to a hand-off kit on LinkedIn and plan mode on
Naukri, keeps daily caps low, never scrapes in bulk and never submits for you. Even so,
any assisted fill on these sites is your choice and your risk. Read the current terms
before you use assist mode. This is not legal advice.

## Architecture

```mermaid
flowchart TB
    you(["You"])

    subgraph cc["Claude Code"]
        skills["Skills"]
        agents["Agents"]
        guard["Guard hook"]
    end

    subgraph local["Your machine"]
        cli["jobwise CLI"]
        data[("Workspace")]
    end

    browser["jobwise-browser"]
    sites(["Job sites"])

    you -->|asks| skills
    skills -->|delegates| agents
    agents -->|proposals| skills
    skills -->|runs| cli
    cli -->|reads, writes| data
    skills -->|fills forms| browser
    guard -.->|asks you first| browser
    browser --> sites
    you ==>|final submit| sites
```

- **Skills** (25, run as `/jobwise:<name>`) are the workflows. **Agents** (7) research
  and analyse in parallel, return structured JSON envelopes with proposed writes, and
  never write anything themselves.
- **The jobwise CLI** (`scripts/jobwise.py`, standard-library Python) is the only
  component that changes your data. It scores resumes, job fit and scam risk, keeps the
  tracker in SQLite with xlsx and csv import and export, and logs every write to the
  audit trail.
- **The workspace** is two local folders: `~/Jobwise` (database, profile, resumes,
  reports, audit log) and `~/.jobwise` (config, browser profile, daily caps). Nothing is
  uploaded by Jobwise.
- **`jobwise-browser`** (Playwright MCP, visible Chromium) fills application forms. The
  **guard hook** asks you before any click, key press, upload or script that could
  submit, and fails closed. You click every final submit yourself.

Safety has four layers: the workflow policy in every skill, minimal tool lists for
agents, the browser guard hook, and adversarial evals. No single layer is treated as a
guarantee. The full specification is in [docs/architecture.md](docs/architecture.md).

## Contributing

Contributions are welcome: new regions and job boards (as reference files), scoring
improvements, evals and documentation. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, test commands and skill-writing rules. Report security issues as
described in [SECURITY.md](SECURITY.md).

## License and disclaimer

Jobwise is released under the [MIT License](LICENSE). Credits for borrowed ideas are in
[NOTICE](NOTICE). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

Jobwise is provided as is, without warranty. It does not give legal, tax, immigration
or financial advice. Salary, tax and in-hand figures are estimates. Scam checks can miss
fraud and can flag genuine postings. You are responsible for what you submit, what you
send, and how you use third-party sites.
