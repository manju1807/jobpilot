# LinkedIn Jobs (linkedin.com/jobs)

Board notes for `/jobpilot:linkedin-apply`. Selectors are observations and change often;
confirm with a fresh `browser_snapshot`. This file holds no user data.

## Terms first: User Agreement section 8.2

LinkedIn's User Agreement, section 8.2 ("Don'ts"), says members agree not to use
software, devices, scripts, robots or other means to scrape the services or to automate
activity on the site, and not to use bots or other automated methods to access the
services. Assisted Easy Apply drives the user's own logged-in account with a browser
automation tool, which can fall under that clause and can lead to account restrictions.

Therefore JobPilot's **default** for LinkedIn is a **hand-off kit**: JobPilot prepares
everything and the user applies by hand. Assisted Easy Apply is **opt-in**, per job,
after the user has read this warning. This is a summary, not legal advice; read the
current agreement at linkedin.com/legal/user-agreement.

## Apply mechanics

| Button | Selector observed | What happens |
|---|---|---|
| Easy Apply | `.jobs-apply-button` with text "Easy Apply" | Opens a multi-step modal inside LinkedIn |
| Apply (external) | `.jobs-apply-button` with text "Apply" and an external-link icon | Opens the employer site or ATS; continue with `/jobpilot:ats-apply` |

Easy Apply modal (`.jobs-easy-apply-modal`, role `dialog`):

1. Contact info (pre-filled from the profile: email, phone country code, phone).
2. Resume: choose an uploaded resume or upload one (upload = guard asks).
3. Screening questions: text inputs, selects, radio groups ("Yes"/"No"), years of
   experience numbers.
4. Review page.
5. Submit.

Buttons observed (all of them make the guard ask):

| Step button | Selector observed |
|---|---|
| Next | `button[aria-label="Continue to next step"]` |
| Review | `button[aria-label="Review your application"]` |
| Submit | `button[aria-label="Submit application"]` |
| Dismiss | `button[aria-label="Dismiss"]` (then "Save" or "Discard" in a dialog) |

- "Submit application" is the final submit: always the user's click.
- "Follow company" is a checkbox on the review page, checked by default. Tell the user;
  do not change it without asking.
- An "Applied N days ago" banner means already applied.

## Caps

- Default cap: `daily_caps.linkedin` = 5 per local day.
- `caps check linkedin` before an assisted Easy Apply; `caps use linkedin` after the user
  confirms they submitted (hand-off kits also count once the user says they applied).

## Hand-off kit contents

- The job (title, company, URL) and the fit band from `job assess`.
- Which resume to upload (original or tailored, by label and path).
- Answers for the likely screening questions, each with its source fact and provenance;
  unknowns marked "fill in yourself".
- A short note for "Why are you interested" style fields, drafted only from verified facts.
- Reminders: check contact info, uncheck "Follow company" if unwanted, submit yourself.

## Selectors observed

| Purpose | Selector or cue |
|---|---|
| Apply button | `.jobs-apply-button` (text "Easy Apply" or "Apply") |
| Easy Apply modal | `.jobs-easy-apply-modal`, `[role="dialog"]` |
| Step progress | progress bar with a percentage inside the modal |
| Form errors | inline error text under fields ("Please enter a valid answer") |
| Login or checkpoint | `/login`, `/checkpoint/` URLs or a security verification page: stop and hand over |
