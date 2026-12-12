---
name: help
description: Lists every Jobwise skill grouped by stage of the job search, with what each one does and how to call it, marks the skills the user must type themselves, lists the actions that have no skill of their own (status, export, delete-all, settings, browser backend, audit log), shows a one-line summary of the user's workspace, and explains one skill in more detail when named. Use when the user runs /jobwise:help, asks what Jobwise can do, which commands or skills exist, how to use a particular Jobwise skill, or seems lost about where to start.
argument-hint: "[skill name or topic]"
---

# Jobwise help

Show the user what Jobwise can do and how to call it. This skill only reads: it never
runs a write, and it never starts another skill on its own.

All commands use the Jobwise CLI with `--json`:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" <command> --json
```

If `python` is not found, try `python3` (macOS and Linux) or `py -3` (Windows).

## Step 1 - Workspace state

Run `status --json`.

- Exit code 4 (`not initialised`): say "Jobwise is not set up yet. Type
  `/jobwise:setup` to start." Then show the catalogue below.
- Exit code 0: show one line, for example "Workspace `~/Jobwise` (region india):
  34 profile facts, 1 resume, 5 jobs, 2 applications." Use `data.counts`.
- Any other failure: show the error and suggest `/jobwise:doctor`.

## Step 2 - One skill or the whole catalogue

If `$ARGUMENTS` names a skill (with or without the `/jobwise:` prefix) or a topic such as
"apply", "resume" or "tracker":

1. Find the matching skill or skills in the catalogue.
2. Read `${CLAUDE_PLUGIN_ROOT}/skills/<name>/SKILL.md`. Explain in five lines or fewer
   what it does, what it needs first, its modes or arguments (the `argument-hint`), and
   give one example call.
3. Say whether the user must type it themselves (the *type it* skills below).

Otherwise show the whole catalogue below, as it is, then the closing lines.

## Catalogue

Skills marked *type it* only run when the user types them; Claude cannot start them.
All other skills also start when the user simply asks in plain words.

**Get started**

| Skill | What it does |
|---|---|
| `/jobwise:setup` | *type it*. First run: workspace folder, region, database |
| `/jobwise:doctor` | *type it*. Health check with a fix for every problem |
| `/jobwise:help` | This list, or details on one skill: `/jobwise:help tailor` |
| `/jobwise:next` | Reads your data and tells you the one thing to do next |
| `/jobwise:import` | Brings in what you already have: resume, extension backup, tracker spreadsheet, a list of job links |

**Profile and resume**

| Skill | What it does |
|---|---|
| `/jobwise:profile` | Builds your verified profile from a resume; audit, confirm, sync modes |
| `/jobwise:resume-review` | 100-point resume score, what an ATS sees, top 5 fixes |
| `/jobwise:tailor` | Job-specific resume changes as a diff; blocks invented claims |
| `/jobwise:resume-builder` | Your resume on the built-in one-page template (DOCX, PDF, Markdown); use one fixed resume for every job, or tailor per job |
| `/jobwise:cover-letter` | A short cover letter or "why this role" answer from verified facts, checked for invented claims |

**Find and judge jobs**

| Skill | What it does |
|---|---|
| `/jobwise:job-intake` | Saves one job from pasted text, a URL or a public company board |
| `/jobwise:job-fit` | Fit score 0-100 and band 1-5 against your profile |
| `/jobwise:scam-check` | Fraud signals in a posting or recruiter message |
| `/jobwise:company-research` | Employer credibility and hiring signals, with sources |
| `/jobwise:job-search` | Multi-step work with specialist agents: find and shortlist, prepare an application |

**Apply (you click submit)**

| Skill | What it does |
|---|---|
| `/jobwise:naukri-apply` | Plans Naukri applications or fills the questionnaire |
| `/jobwise:linkedin-apply` | Hand-off kit for LinkedIn; assisted Easy Apply is opt-in |
| `/jobwise:ats-apply` | Fills Greenhouse, Lever, Ashby and Workday forms |
| `/jobwise:autopilot` | Autopilot mode: one approval per batch, then it applies on company portals, LinkedIn and Naukri and logs each one (safe mode is the default) |
| `/jobwise:add-extension` | *type it*. Loads the autofill extension into the Jobwise browser |

**Track and improve**

| Skill | What it does |
|---|---|
| `/jobwise:track` | Log applications, update statuses, follow-ups due, Excel or CSV tracker, calendar file, read-only Gmail check |
| `/jobwise:weekly-review` | Funnel, response rate and one experiment for next week |
| `/jobwise:upskill-gap` | The skills you miss most often, as a 2-6 week plan |

**Network, interview and offer**

| Skill | What it does |
|---|---|
| `/jobwise:outreach` | Referral, recruiter, follow-up and thank-you drafts (you send them) |
| `/jobwise:company-contacts` | Find companies' published careers or HR addresses every day, export only the new ones, and draft personalised emails to them (you send them) |
| `/jobwise:interview` | Prep, mock interview, debrief and thank-you note |
| `/jobwise:salary` | Pay research, offer comparison, negotiation prep |

**Ask in plain words (no skill needed)**

| Say | Claude runs |
|---|---|
| "Show my Jobwise status" | `status --json` |
| "Export all my Jobwise data" | `export --json` (asks where first) |
| "Delete all my Jobwise data" | `delete-all` (lists what goes, then asks you to confirm) |
| "Change my fit threshold to 3.5" | `config set fit_threshold 3.5 --json` |
| "Use my installed Chrome for the Jobwise browser" | `browser config --backend chrome --json` |
| "What has Jobwise done lately?" | `audit list --json` |
| "Score all my new jobs" | `job triage --json` (preview with `--dry-run` first) |
| "Watch Example Co's Greenhouse board" | `watch add greenhouse <board> --json`, then `watch run --json` |
| "Show me a dashboard" | `report dashboard --json` (an HTML file you open in a browser) |
| "Put my follow-ups and interviews in my calendar" | `app export --ics <file>.ics --json` |
| "Back up my data" / "Undo that import" | `backup create --json` / `backup list --json`, then `backup restore <name> --yes` after you confirm |
| "Stop the start-of-session note" | `config set session_note false --json` |

## Closing lines

End with these three lines, adapted to the state from step 1:

- New here: `/jobwise:setup`, then `/jobwise:import` or `/jobwise:profile build`.
- Not sure what to do now: `/jobwise:next`.
- The full walkthrough is in `docs/user-guide.md` in the plugin folder
  (`${CLAUDE_PLUGIN_ROOT}/docs/user-guide.md`).

Keep the reply to the catalogue and these lines: no extra advice.
