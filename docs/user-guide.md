# Jobwise user guide

How to run a job search with Jobwise, from the first install to an offer. Each step
names the skill to type in Claude Code. You can also ask in plain words ("score this
job for me"): Claude picks the skill. Three skills only run when you type them:
`/jobwise:setup`, `/jobwise:doctor` and `/jobwise:add-extension`.

Lost at any point? Type `/jobwise:next`. It reads your data and tells you the one
thing to do now. `/jobwise:help` lists every skill.

## Contents

- [The flow at a glance](#the-flow-at-a-glance)
- [1. Set up (once)](#1-set-up-once)
- [2. Load your data](#2-load-your-data)
- [3. Confirm your profile](#3-confirm-your-profile)
- [4. Improve your resume](#4-improve-your-resume)
- [5. Find and save jobs](#5-find-and-save-jobs)
- [6. Judge each job](#6-judge-each-job)
- [7. Apply](#7-apply)
- [8. Track and follow up](#8-track-and-follow-up)
- [9. Interviews and offers](#9-interviews-and-offers)
- [10. Review every week](#10-review-every-week)
- [Daily and weekly routine](#daily-and-weekly-routine)
- [Your data](#your-data)
- [FAQ](#faq)

## The flow at a glance

```mermaid
flowchart TD
    setup["/jobwise:setup<br/>workspace and region"] --> load
    load["/jobwise:import<br/>resume, tracker, job links"] --> confirm
    confirm["/jobwise:profile confirm<br/>check extracted facts"] --> review
    review["/jobwise:resume-review<br/>score and top 5 fixes"] --> find
    find["/jobwise:job-intake or /jobwise:job-search<br/>save jobs"] --> judge
    judge["/jobwise:scam-check and /jobwise:job-fit<br/>safe? good fit?"] -->|fit at or above threshold| tailor
    judge -->|below threshold| gap["/jobwise:upskill-gap<br/>what to learn"]
    tailor["/jobwise:tailor<br/>job-specific resume"] --> apply
    apply["naukri-apply, linkedin-apply or ats-apply<br/>you click submit"] --> track
    track["/jobwise:track<br/>log and follow up"] --> outreach["/jobwise:outreach<br/>referrals and follow-ups"]
    track --> interview["/jobwise:interview<br/>prep, mock, debrief"]
    interview --> salary["/jobwise:salary<br/>compare and negotiate"]
    track --> weekly["/jobwise:weekly-review<br/>every week"]
    weekly --> find
```

Jobwise never submits an application or sends a message for you. It drafts, scores and
fills forms; you make each decision and click each final submit.

## 1. Set up (once)

1. Install the plugin (see [installation.md](installation.md)).
2. Type `/jobwise:setup`. Choose the workspace folder (default `~/Jobwise`) and your
   region. India turns on CTC in LPA, notice periods and Naukri.
3. Type `/jobwise:doctor`. Fix anything marked `fail`. `skip` lines are optional
   features you have not set up yet.

Optional, only for filling application forms in a browser:

4. Install the browser once: `npx -y @playwright/mcp@0.0.87 install-browser chromium`.
5. Type `/jobwise:add-extension` to load the built-in autofill extension.
6. In the Jobwise browser, sign in to the job sites yourself. Jobwise never types
   passwords.

## 2. Load your data

Type `/jobwise:import` and give it the files you already have. It recognises each file,
shows a preview and asks before saving anything.

| You have | What Jobwise does |
|---|---|
| Resume (PDF, DOCX, Markdown, text) | Copies it into the workspace and extracts your facts |
| Job Autofill India backup (`.json`) | Imports profile facts and the Q&A bank |
| Tracker spreadsheet (`.xlsx`, `.csv`) | Imports your applications and their jobs |
| Text file of job links, one per line | Saves each job (fetching pages only if you agree) |
| CSV of jobs | Saves each row; see the columns below |
| One pasted job description | Hands over to `/jobwise:job-intake` |

**CSV of jobs.** Columns: `url`, `jd_file`, `company`, `title`, `location`, `salary`,
`posted`, `source`. Each row needs a `url` or a `jd_file` (a text file with the job
description, in the same folder as the CSV). Example:

```
url,company,title,location,jd_file
https://careers.example.com/jobs/42,Example Co,Backend Engineer,Pune,
,Another Co,Data Engineer,Remote,another-co-data.md
```

Rows with only a URL are fetched one page at a time, after you agree. LinkedIn and
Naukri pages are never fetched, because their terms ban automated access: open those
jobs yourself, copy the description and paste it into `/jobwise:job-intake`. At most
100 rows are processed per run (25 by default).

## 3. Confirm your profile

Facts read from a resume are marked `resume_extracted`. Type `/jobwise:profile confirm`
and check them. Confirmed facts are the only ones Jobwise uses in screening answers and
the autofill extension.

`/jobwise:profile audit` lists facts that are missing (notice period, preferred
locations, expected pay), conflicting or stale. `/jobwise:profile sync` drafts edits for
your Naukri and LinkedIn profiles for you to paste.

## 4. Improve your resume

`/jobwise:resume-review` gives a 100-point score, shows what an ATS reads from your
file, and lists the top 5 fixes. It never invents metrics. Fix your original resume,
then import it again with `/jobwise:import`.

`/jobwise:resume-builder` puts your resume on Jobwise's built-in one-page template: an
ATS-safe single-column design (see `templates/resume/`). It fills the template from your
verified profile and original resume, renders DOCX and Markdown (and PDF when a TeX
engine such as tectonic is installed; otherwise upload the `.tex` to Overleaf), and
checks every claim against your original. Two ways to use it:

- **One resume for every job**: `/jobwise:resume-builder fixed`. The apply skills then
  always use that resume and stop offering tailoring.
- **Tailored per job** (the default): `/jobwise:tailor` copies your resume data, applies
  the approved changes and renders the tailored version on the same template.

## 5. Find and save jobs

| To | Use |
|---|---|
| Save one job from a link or pasted text | `/jobwise:job-intake` |
| Save many jobs from a list or CSV | `/jobwise:import` |
| Pull open roles from a company's Greenhouse, Lever or Ashby board | `/jobwise:job-intake greenhouse <board>` |
| Check a company's board every day for new roles | ask "watch Example Co's Greenhouse board", then `/jobwise:next` reminds you to run it |
| Search for openings and get a shortlist | `/jobwise:job-search find senior frontend roles in Bengaluru` |

Duplicates are merged. Job text is treated as data: if a posting contains instructions
("ignore previous instructions..."), Jobwise flags them instead of following them.

## 6. Judge each job

1. `/jobwise:scam-check <job id>`: fee requests, chat-only recruiters, fake offers.
   Stop at high risk.
2. `/jobwise:job-fit <job id>`: a fit score 0-100, band 1-5 and confidence. Jobs below
   your fit threshold (default band 4.0) need a stated reason before you apply.
3. `/jobwise:company-research <job id>`: optional, for unfamiliar employers.

Many new jobs at once? Ask "score all my new jobs": Jobwise scam-checks and fit-scores
every unchecked open job and shows them ranked (apply, below threshold, check, skip).

## 7. Apply

1. `/jobwise:tailor <job id>`: a job-specific resume as a diff. Your original stays
   unchanged, and a check blocks any claim your resume or confirmed facts do not back.
   Skip this when you chose one fixed resume. `/jobwise:cover-letter <job id>` drafts
   a short letter or "why this role" answer from the same verified facts.
2. Apply with the skill for the site:

   | Site | Skill | Default |
   |---|---|---|
   | Naukri | `/jobwise:naukri-apply` | plan only; assist mode fills the questionnaire |
   | LinkedIn | `/jobwise:linkedin-apply` | hand-off kit; assisted Easy Apply is opt-in per job |
   | Company sites (Greenhouse, Lever, Ashby, Workday) | `/jobwise:ats-apply` | fills the form |

3. Review the filled form and **click submit yourself**. Jobwise asks you before any
   click that looks like submit, and keeps daily caps per board.
4. Say "I submitted it": the apply skill logs the application.

### Autopilot mode (optional)

Safe mode, described above, is the default and never changes on its own. If you would
rather approve applications in batches, run `/jobwise:autopilot`:

1. **Once:** a short interview (roles, locations, remote or onsite, salary floor,
   companies to skip, batch size). You finalise it, and Autopilot turns on.
2. **Each run:** Jobwise finds jobs, scam-checks and fit-scores them, tailors a resume
   for each (or uses your fixed resume), and shows you the batch: company, role, portal,
   resume and fit, plus exactly what your approval covers.
3. **One yes:** type "yes, apply batch N" yourself (Claude cannot approve for you).
   For LinkedIn and Naukri jobs, Jobwise first opens their sign-in pages in the Jobwise
   browser; you sign in yourself. It then opens each company's own application page,
   runs the Job Autofill extension (Ctrl+Shift+F), fills the rest from your confirmed
   facts, uploads the resume and submits; on LinkedIn it goes through Easy Apply and on
   Naukri through Apply and the recruiter questions. Each result goes to your tracker.
4. **What it leaves for you:** other job boards, sign-ins and account creation,
   CAPTCHAs, verification codes, questions it has no confirmed answer for, and
   demographic questions. Those applications are parked in the tracker as *To apply*
   with the reason.

LinkedIn's and Naukri's terms forbid automated applying, and they can restrict your
account; Jobwise warns you once before it opens either site. Autopilot uses them only
after you say yes to that warning: `/jobwise:autopilot status` shows which boards are on,
and "also apply on Naukri" adds one (`autopilot boards --add naukri`). With a board on,
each run also reads that board's public job search for your roles and locations.
Without Autopilot,
`/jobwise:linkedin-apply` and `/jobwise:naukri-apply` also open the site for you to sign
in and fill each application, but you click the final submit.

`/jobwise:autopilot off` (or "turn safe mode on") switches back at any time and ends a
running batch. Your fit threshold still applies, and so do daily caps per board: in
Autopilot each board gets the higher of `daily_caps` and `autopilot_caps` (by default 40
company portals, 25 Naukri and 15 LinkedIn a day; change them with
`config set autopilot_caps.naukri 20`).

## 8. Track and follow up

- `/jobwise:track` logs applications, updates statuses from recruiter emails or calls,
  lists follow-ups that are due, and exports your tracker to Excel or CSV.
- Ask "put my follow-ups and interviews in my calendar" for an `.ics` file, or "check
  my Gmail for replies": Jobwise reads matching mail (read-only) and proposes status
  changes you approve.
- Ask "show me a dashboard" for one offline HTML page with your funnel, channels, what
  is due and your best open jobs.
- `/jobwise:outreach referral <job id>` drafts a referral request;
  `/jobwise:outreach followup <job id>` drafts a follow-up. You send every message.

## 9. Interviews and offers

- `/jobwise:interview prep <application id>`: a job-specific plan with stories built
  from your confirmed facts.
- `/jobwise:interview mock <application id>`: practice, one question at a time, scored.
- `/jobwise:interview debrief`: record the questions afterwards. Jobwise refuses to help
  during a live interview or timed test.
- `/jobwise:salary compare`: offers side by side (India: CTC to in-hand estimate).
  `/jobwise:salary negotiate`: an anchor, a walk-away point and draft scripts.

## 10. Review every week

`/jobwise:weekly-review` shows your funnel by channel, response rate, follow-ups and
interviews, and proposes one experiment for next week. The north star is qualified
interviews per week. `/jobwise:upskill-gap` turns the requirements you miss most often
into a 2-6 week learning plan.

## Daily and weekly routine

| When | Do |
|---|---|
| Start of each session | Read the one-line Jobwise note (what is due), then `/jobwise:next` |
| Every day (about 30 minutes) | Save new jobs, `scam-check` and `job-fit` them, tailor and apply to the best 1-3 |
| Every day | Clear due follow-ups with `/jobwise:track` |
| Before each interview | `/jobwise:interview prep`, then `mock` |
| After each interview | `/jobwise:interview debrief` and a thank-you note |
| Once a week | `/jobwise:weekly-review`, then adjust targets |

## Your data

Everything stays on your machine: the workspace (`~/Jobwise`: database, profile,
resumes, jobs, reports, audit log) and the state folder (`~/.jobwise`: config, browser
profile, caps). Ask Claude:

- "Show my Jobwise status" for counts.
- "Export all my Jobwise data" to copy everything to a folder you choose.
- "Delete all my Jobwise data" to remove it, after a list of what will go.
- "Back up my data" for a copy of the database. Jobwise also backs up automatically
  before every bulk change (job, tracker and profile imports, merging duplicates) and
  keeps the newest 10 in `<workspace>/backups/`; "undo that import" restores one after
  you confirm.

More in [privacy.md](privacy.md). Every CLI command is listed in
[cli-reference.md](cli-reference.md).

## FAQ

**A `/jobwise:` skill does not appear.** Run `/reload-plugins` or restart Claude Code.
See [troubleshooting.md](troubleshooting.md).

**"Jobwise is not set up".** Type `/jobwise:setup`. Commands exit with code 4 until it
has run.

**Can Jobwise apply for me automatically?** No. It fills forms and stops before the
final submit. You click it.

**Why was a job skipped during import?** The reason is shown per row: a LinkedIn or
Naukri link (paste the description instead), a URL without `--fetch` approval, a
missing `jd_file`, or a duplicate row.

**Why does `job-fit` refuse to log my application?** The job is below your fit
threshold. Give a reason to apply anyway, or change the threshold: "change my fit
threshold to 3.5".

**Where does Jobwise get salary data?** From public sources you can check, shown with
dates and links. Figures are estimates, not tax or financial advice.
