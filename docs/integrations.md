# Integrations

Every integration is optional. Profile, resume review, job intake, job fit, scam check
and tracking work with Python alone. This page covers the browser, the autofill
extension, Google Workspace, Claude in Chrome and public ATS feeds.

## jobwise-browser

`jobwise-browser` is a [Playwright MCP](https://github.com/microsoft/playwright-mcp)
server, declared in the plugin's `.mcp.json`:

```
.mcp.json  ->  node "${CLAUDE_PLUGIN_ROOT}/integrations/browser/launch.mjs"
launch.mjs ->  npx -y @playwright/mcp@0.0.87 --config ~/.jobwise/playwright.json
```

- The Playwright MCP version is pinned, so an upstream release cannot change the tools
  under the guard without a Jobwise release.
- The browser is visible (`headless: false`) and uses a persistent profile in
  `~/.jobwise/browser-profile`. You sign in to each job site by hand, once. Jobwise
  never types passwords, one-time codes or security answers.
- `python scripts/jobwise.py browser config` writes `playwright.json`.
  `browser status` shows the config, the extension copy and the pinned version.
- After changing the config, restart Claude Code or reconnect the server with `/mcp`.

### Backends

| Backend | Browser | Extension loading | Use when |
|---|---|---|---|
| `playwright` (default) | Playwright's Chromium | Yes | Normal use, and always with the autofill extension |
| `chrome` | Installed Google Chrome | No | A site works only in branded Chrome and you do not need the extension |

Switch with `browser config --backend playwright` or `--backend chrome`. Both use the
same profile folder. Pick one and keep it, because Chrome may upgrade a profile that
Chromium then cannot read.

### Guard and audit hooks

The plugin's `hooks/hooks.json` matches every `jobwise-browser` tool:

- **PreToolUse guard.** Snapshots, screenshots, navigation and waits are allowed.
  Typing, form filling, selecting and hovering are allowed and audited. Claude Code
  asks you first for clicks on anything that looks like submit, apply, send, confirm,
  next, save, upload, pay or agree (or has no label), for Enter and key combinations, for
  file uploads, drags, dialogs, and for page scripts. Unknown tools also ask. The guard
  fails closed: if it cannot read the tool call, it asks.
- **PostToolUse audit.** Every browser action except read-only ones is written to
  `audit_events` and `<workspace>/audit/audit.jsonl`.
- `JOBWISE_GUARD=off` disables the guard and prints a warning on every call. Use it
  only for debugging.

The guard never grants a permission. Allowing `jobwise-browser` in your Claude Code
permission settings removes the prompts for snapshots and typing, but the guard still
asks for the risky actions.

Full details: [integrations/browser/README.md](../integrations/browser/README.md).

## The autofill extension

Jobwise ships the built **Job Autofill India** extension in
`integrations/extension/job-autofill-india/` (provenance and update steps:
[integrations/extension/README.md](../integrations/extension/README.md)).
`/jobwise:add-extension` loads it into `jobwise-browser` with
`browser config --extension bundled`. You can give the folder of your own unpacked
Manifest V3 extension instead:

1. It uses the bundled extension, or finds `manifest.json` in the folder you give or in
   its `dist/` subfolder.
2. It copies that folder to `~/.jobwise/extension/<slug>/`. Chromium derives an
   unpacked extension's ID from its path, so the stable copy keeps the same ID, and the
   extension's stored data survives rebuilds or a moved source folder.
3. It adds `--disable-extensions-except` and `--load-extension` for the copy.
4. Optionally, it syncs your Jobwise profile and Q&A bank into the extension's storage
   (`jaf_profile`, `jaf_qa_bank`). The Q&A bank is merged, never replaced. This step runs
   a page script, so the guard asks you once.

Since Chrome 137, branded Google Chrome ignores `--load-extension`. The extension works
only with the default Chromium backend.

The backup format is `{format: "job-autofill-india", version: 2, exported_at, profile,
qa_bank}`. `profile import-extension <backup.json>` and `profile export-extension` read
and write it.

## Google Workspace (Gmail, Calendar, Drive)

Jobwise does not ship a Google integration. If you want Claude to read recruiter
emails, see interview invites or save outreach drafts in Gmail, you can add a Google
Workspace MCP server yourself. Keep it **read-only**, or at most **draft-only**.
Jobwise's skills never send email. `/jobwise:outreach` can place an approved draft in
Gmail drafts when a Gmail MCP server is connected, and you send it yourself.

Setup steps and the recommended restrictions are in
[integrations/google-workspace/README.md](../integrations/google-workspace/README.md).

## Claude in Chrome

Claude in Chrome is Anthropic's browser extension. It lets Claude act in your everyday
Chrome profile. Jobwise does not use it, and **Jobwise's guard does not cover it**: the
guard hook only matches `jobwise-browser` tools.

- Use `jobwise-browser` for every apply workflow. The apply skills are written for its
  tools and its guard.
- If you choose to use Claude in Chrome on a job site anyway, rely on its own permission
  prompts, approve each action yourself, and keep the final submit to yourself, as
  described in [references/safety.md](../references/safety.md).
- Your everyday profile holds far more than job sites (email, banking, social media).
  The separate `jobwise-browser` profile limits what a mistake can reach.

## Public ATS feeds

`job feed <greenhouse|lever|ashby> <board>` imports open roles from an employer's public
job-board API. No login is needed. `/jobwise:job-intake` and the
`job-market-researcher` agent use it.

| ATS | Endpoint | `<board>` is |
|---|---|---|
| Greenhouse | `https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | the token in `boards.greenhouse.io/<token>` |
| Lever | `https://api.lever.co/v0/postings/{board}?mode=json` | the name in `jobs.lever.co/<name>` |
| Ashby | `https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true` | the name in `jobs.ashbyhq.com/<name>` |

A job that is already saved (same source id, or same company, title and location) is
updated rather than added twice; `job dedup` merges near-duplicates. `job add --url <url>` fetches one job
page, with a `Jobwise/<version>` user agent, a timeout and a size cap. Jobwise never
crawls a site or scrapes logged-in pages. Workday has no public feed: use
`/jobwise:ats-apply` with a job saved from a pasted description or URL.

Everything fetched from the web is wrapped as untrusted content. Instructions inside a
job description are never followed.

## Adding a board or region

New boards and regions are files only: `references/boards/<board>.md`,
`references/regions/<region>.md`, and optionally a feed adapter in
`scripts/jobwise/jobs/feeds.py`. See [CONTRIBUTING.md](../CONTRIBUTING.md).
