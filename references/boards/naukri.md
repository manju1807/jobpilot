# Naukri (naukri.com)

Board notes for `/jobpilot:naukri-apply`. Selectors are observations, not a contract:
Naukri changes its markup often, so always confirm with a fresh `browser_snapshot`.
This file holds no user data.

## Apply mechanics

A Naukri job page shows **one** of two buttons:

| Button | Selector observed | What happens |
|---|---|---|
| Apply | `#apply-button` | **Submits the application immediately** with the Naukri profile and resume. There is no review or confirmation page. Sometimes a chatbot questionnaire drawer opens first (see below); answering its last question submits. |
| Apply on company site | `#company-site-button` | Opens the employer's own site or ATS in a new tab. Nothing is sent to the employer by Naukri. Continue with `/jobpilot:ats-apply` for that site. |

Rules that follow from this:

- Clicking `#apply-button` **is** the final submit. JobPilot never clicks it on its own.
  The user clicks it, or JobPilot clicks it only after the user approves the guard's
  permission prompt for that exact click. The guard asks for any element whose text or
  selector contains "apply".
- An "Applied" label (or a disabled apply button) means the user already applied. Do not
  apply twice; record or update the application instead.
- "Apply on company site" jobs count against the `ats` cap, not `naukri`, when the user
  applies on the employer site.

## Job IDs

- The job ID is the trailing number in the job URL, for example
  `https://www.naukri.com/job-listings-frontend-developer-fictional-co-bengaluru-3-to-6-years-101226500123`
  has job ID `101226500123`.
- Observed heuristic: job IDs whose last six digits start with `5` (`...5xxxxx`) are
  usually **aggregated company-site postings**: Naukri lists them, but applying happens
  on the employer site. Treat this as a hint only; the button on the page decides.
- Use the job ID as `source_job_id` with `source` `naukri` so dedup works.

## Chatbot questionnaire drawer

Some recruiters attach screening questions. After the user clicks Apply, a side drawer
opens with a chat-style transcript and a text input or chips (yes/no, options).
Class names have been seen to contain `chatbot`, but do not rely on them. Detect it
from the snapshot: a dialog or drawer with recruiter questions and a reply box or option
chips, often with a "Save" or send-arrow button.

- Fill answers only from facts that are not `ai_inferred` (`profile show --json`).
- Unknown answers stay blank. Ask the user, or hand over.
- The send/Save button on the last question submits the application. It is the user's
  click (the guard asks for "save", "send", "submit" and similar).
- Typical questions: total experience, current and expected CTC (LPA), notice period,
  current location, willingness to relocate, specific skill years. India conventions are
  in `references/regions/india.md` when present.

## Caps

- Default JobPilot cap: `daily_caps.naukri` = 10 per local day (`config get daily_caps`).
- Run `caps check naukri` before assisting; run `caps use naukri` only after the user
  confirms they submitted.
- Quality beats volume: a few well-fitted applications get more recruiter views than many
  generic ones, and bursts of applications can trigger Naukri's own limits.

## Terms summary (not legal advice)

Naukri's terms of use restrict automated access, scraping and misuse of the service and
make the account holder responsible for activity on the account. JobPilot therefore:

- never logs in for the user, stores passwords or bypasses CAPTCHA or OTP;
- never scrapes listings in bulk or other people's data;
- never submits on its own: the human clicks Apply or approves that one click;
- keeps daily volume low through caps.

Read the current terms on naukri.com before relying on any automation.

## Selectors observed

| Purpose | Selector or cue |
|---|---|
| Direct apply (submits) | `#apply-button` |
| Company-site apply | `#company-site-button` |
| Already applied | button or label text "Applied" |
| Job title / company | page `h1`, company link near the title |
| Experience, salary, location | the job header's details row |
| Chatbot drawer | drawer or dialog with recruiter questions plus a reply input or chips (class names may contain `chatbot`) |
| Login wall | "Login" / "Register" prompts or a redirect to the login page: stop, the user signs in by hand |
