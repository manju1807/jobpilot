# Workday (myworkdayjobs.com and employer career sites)

Board notes for `/jobpilot:ats-apply`. Workday sites are per-employer "tenants", for
example `https://<employer>.wd5.myworkdayjobs.com/<site>/job/...`. Selectors are
observations; confirm with a fresh `browser_snapshot`. This file holds no user data.

## Accounts

- Most tenants require an account per employer (email + password) before applying.
- JobPilot never creates the password, types it or stores it. The user creates the
  account and signs in by hand in the jobpilot-browser; email verification codes are
  the user's job too.
- If a tenant offers "Apply with LinkedIn" or "Use my last application", mention it and
  let the user choose.

## Apply mechanics

Flow observed (steps vary by tenant):

1. **Apply** (`[data-automation-id="adventureButton"]`), then a choice: "Autofill with
   Resume" (`autofillWithResume`), "Apply Manually" (`applyManually`) or "Use My Last
   Application".
2. **My Information**: name, address, phone, "How did you hear about us?".
3. **My Experience**: work history, education, skills, resume upload
   (`[data-automation-id="file-upload-input-ref"]`; upload = guard asks), websites.
4. **Application Questions**: employer screening questions (work authorisation,
   sponsorship, relocation, notice period, salary expectations).
5. **Voluntary Disclosures** and **Self Identify**: demographic questions. These are the
   user's personal choice: never answer them from inferred data; leave them for the user.
6. **Review**, then **Submit**.

Navigation buttons observed: `[data-automation-id="bottom-navigation-next-button"]`
("Save and Continue" / "Next"), `[data-automation-id="pageFooterNextButton"]`, and on
the review page a "Submit" button. Every one of them makes the guard ask, because
"Save and Continue" also saves data to the employer's system. The final "Submit" is
always the user's click.

Workday pitfalls:

- Resume autofill often mis-parses dates and titles. Check every work-history entry
  against `profile show` facts before moving on.
- Dropdowns are custom widgets (`[data-automation-id="selectWidget"]` / prompt lists):
  open, type to filter, then choose; use `browser_select_option` only for native selects.
- Sessions time out after inactivity; an expired session sends the user back to sign in.
  Stop and hand over.

## Caps

Workday applications count against `daily_caps.ats` (default 15 per local day):
`caps check workday` and `caps use workday` both map to `ats`.

## Terms summary (not legal advice)

Each employer's Workday site has its own terms and privacy notice. The candidate is
responsible for the accuracy of submitted information. JobPilot fills only verified
facts, never invents answers and never submits; the user reviews and submits.

## Selectors observed

| Purpose | Selector or cue |
|---|---|
| Apply | `[data-automation-id="adventureButton"]` |
| Apply manually / autofill | `[data-automation-id="applyManually"]`, `[data-automation-id="autofillWithResume"]` |
| Next / Save and Continue | `[data-automation-id="bottom-navigation-next-button"]`, `[data-automation-id="pageFooterNextButton"]` |
| Resume upload | `[data-automation-id="file-upload-input-ref"]` |
| Field errors | `[data-automation-id="errorMessage"]` |
| Sign in / create account | `[data-automation-id="signInLink"]`, `[data-automation-id="createAccountLink"]`: user only |
