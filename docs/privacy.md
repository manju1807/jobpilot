# Privacy

JobPilot is local-first. It has no server, no account and no telemetry. Everything it
stores is on your machine, in two folders you control.

## What is stored where

### Workspace (`~/JobPilot`, or `JOBPILOT_HOME`)

| Item | Contents |
|---|---|
| `jobpilot.db` | SQLite database: profile facts with provenance, resumes, jobs, assessments, applications, contacts, outreach drafts, interviews, offers, audit events |
| `profile/` | Profile documents and extension backups you import or export |
| `resumes/original/` | Copies of the resumes you register. Originals are never overwritten |
| `resumes/tailored/` | Tailored versions, each linked to its original and its job |
| `jobs/` | A text snapshot of each saved job description |
| `applications/`, `contacts/` | Working files for applications and outreach |
| `reports/` | Weekly review reports |
| `exports/` | Default target of `export` |
| `audit/audit.jsonl` | Append-only log of every write and every audited browser action |

### State dir (`~/.jobpilot`, or `JOBPILOT_STATE`)

| Item | Contents |
|---|---|
| `config.json` | Settings: workspace, region, currency, caps, fit threshold, apply mode |
| `browser-profile/` | The `jobpilot-browser` profile, including cookies for the sites you sign in to |
| `extension/` | The stable copy of your autofill extension |
| `playwright.json` | Browser configuration |
| `daily-caps.json` | Today's assisted-application counts per board |

**Treat both folders as sensitive.** The browser profile holds signed-in sessions. Keep
the workspace out of public repositories and shared folders, and think twice before
putting it in a cloud-synced folder.

## What leaves your machine

- **The conversation.** Claude Code sends what is in your session to the model provider
  you use, as it does for any task. That includes resume text, job descriptions and
  command output that skills read. Share only what you are comfortable sharing.
- **Web requests you ask for.** `job add --url`, `job feed` and web research fetch public
  pages and public ATS APIs. They send a `JobPilot/<version>` user agent and nothing
  about you.
- **The browser.** Sites you visit in `jobpilot-browser` see what any browser shows them.
  Form data is sent only when you click submit.
- **Nothing else.** No analytics, crash reports or usage pings.

## What JobPilot will not collect

- Passwords, one-time codes or security answers. You sign in by hand.
- Private data about other people. Contacts hold public, professional details only, and
  `contact add` rejects personal phone numbers and personal email addresses.
- Anything behind a login wall that you did not open yourself.

## Export

```
python scripts/jobpilot.py export --out <folder>
```

`export` writes every database table as JSON plus your profile files into a new or empty
folder. Without `--out` it writes to `<workspace>/exports/jobpilot-export-<timestamp>/`.
Put exports you want to keep outside the workspace, because `delete-all` removes the
workspace's `exports/` folder too.

The tracker also exports as a spreadsheet: `app export --xlsx <path>` or
`app export --csv <path>`.

## Delete everything

```
python scripts/jobpilot.py delete-all --yes
python scripts/jobpilot.py delete-all --yes --include-state
```

- Without `--yes` it refuses and lists what it would delete.
- With `--yes` it permanently removes the database and the workspace data folders.
  `--include-state` also removes `config.json`, the browser profile, the extension copy
  and the caps file.
- It only deletes from a workspace that contains `jobpilot.db`, and it refuses to run on
  a home folder or a drive root.
- There is no undo. Export first if you want a copy.

Uninstalling the plugin does not delete these folders.

## Personal use and India's DPDP Act

JobPilot is built for an individual managing their own job search on their own
computer. India's Digital Personal Data Protection Act, 2023 does not apply to personal
data processed by an individual for a personal or domestic purpose. Using JobPilot for
your own job search falls in that category. Recruiter and referrer details you save are
public, professional information, kept for your own outreach.

If you use JobPilot for anything else, such as running searches for clients or as a
recruiter or placement agency, you may be a data fiduciary under the DPDP Act, or a
controller under the GDPR and similar laws, with duties such as notice, consent,
security and deletion. JobPilot is not designed for that use. This section is general
information, not legal advice.
