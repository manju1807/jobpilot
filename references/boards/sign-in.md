# Sign in first: LinkedIn and Naukri

`/jobwise:linkedin-apply`, `/jobwise:naukri-apply` and `/jobwise:autopilot` open the
board in the jobwise-browser and let the user sign in before any job is opened. The
browser keeps a persistent profile, so the user usually signs in once and stays signed in.

| Board | Sign-in page | Signed in when the snapshot shows |
|---|---|---|
| LinkedIn | `https://www.linkedin.com/login` | the URL is `/feed/` (or any page with the "Me" menu and no "Sign in" button) |
| Naukri | `https://www.naukri.com/nlogin/login` | the URL is `/mnjuser/homepage` (or a page with "View profile" and no "Login" button) |

## Steps

1. `browser session start --minutes 240` (the guard then checks every browser server).
2. `browser_navigate` to the sign-in page, then `browser_snapshot`.
3. Already signed in: say so in one line and continue.
4. Otherwise tell the user: "The <board> sign-in page is open in the Jobwise browser.
   Sign in there yourself (password, OTP and any security check are yours), then tell me
   when you are done." Wait for their reply.
5. `browser_snapshot` again. Still not signed in: say what the page shows and wait again.
   Never type a password, OTP or verification code, never solve a CAPTCHA, never click
   "Sign in with Google" or similar for the user.
6. Signed in: start applying.

If the jobwise-browser is not available (doctor's `playwright` or `chromium` check
warns), say so, give the fix from `doctor --json`, and fall back to the hand-off kit or
plan, which needs no browser.

## The boards' terms

Show this once per session, before the first sign-in, and continue only after a clear yes:

> LinkedIn's User Agreement (section 8.2) and Naukri's terms prohibit bots and other
> automated means of applying or using the site. Applying through the Jobwise browser
> automates your signed-in account, which may break those terms and could get your
> account restricted or banned. That risk is yours. The hand-off kit (LinkedIn) and plan
> (Naukri) avoid it. Continue in the browser?
