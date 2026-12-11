---
name: add-extension
description: Loads the built-in Job Autofill India extension, or the user's own unpacked autofill extension (Manifest V3), into the jobwise-browser by copying its built folder to a stable location and adding the launch flags, then syncs the Jobwise profile and Q&A bank into the extension's storage without overwriting what the extension already has. Use when the user runs /jobwise:add-extension, wants their autofill extension inside the Jobwise browser, or wants to refresh the extension after a plugin update or a rebuild.
disable-model-invocation: true
---

# Add the autofill extension

Load an autofill extension into the jobwise-browser, then sync the profile and Q&A bank
into it. Jobwise ships **Job Autofill India** built in
(`${CLAUDE_PLUGIN_ROOT}/integrations/extension/`), so most users need nothing else. Follow `${CLAUDE_PLUGIN_ROOT}/references/safety.md`. Background on
backends and why branded Chrome ignores `--load-extension`:
`${CLAUDE_PLUGIN_ROOT}/integrations/browser/README.md`.

CLI (add `--json`, read `{"ok", "data", "error"}`):

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" <group> <verb> ... --json
```

If `python` is not found, try `python3` or `py -3`.

## Step 1 - Choose the extension

- **Default: the built-in Job Autofill India.** Use `bundled` as the folder below. It
  needs no download or build, and the profile sync in step 5 is written for it.
- **The user's own extension**, only if they name a folder. It must be a **built**
  Manifest V3 extension: `manifest.json` in the folder itself or in its `dist/` folder.
  If they have only source code, they build it first (for example `npm run build`); do
  not run builds or install packages for them without asking. Step 5 syncs only into an
  extension that uses Job Autofill India's storage format; for any other extension,
  stop after step 3.

To refresh after a plugin update, run this skill again: `browser status --json` shows
`extension.version` (the loaded copy) and `extension.bundled.version`.

## Step 2 - Configure the browser

First run it without confirming, so you can show the user what the extension may do:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" browser config --extension "<folder>" --json
```

`<folder>` is `bundled` for the built-in extension.

- Exit code 1 with `data.needs_confirmation` true: nothing was copied. Show the user
  `data.extension_name`, `data.permissions` and `data.host_permissions` (for example
  `<all_urls>` means the extension can read and change every site you open) and ask
  whether to load it. Only after the user says yes, run:

  ```
  python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" browser config --extension "<folder>" --confirm-permissions --json
  ```

  Never add `--confirm-permissions` on your own judgement.
- It validates `manifest.json` (MV3), refuses folders with symlinks or junctions and
  folders that contain the Jobwise state dir, copies the folder to
  `<state>/extension/<slug>/` (re-running refreshes the copy; the old copy is kept until
  the new one is in place), writes `<state>/playwright.json` with
  `--disable-extensions-except` and `--load-extension`, and saves `extension_path` in the
  config.
- Exit code 2: show the error (missing folder, no manifest, not MV3, symlink, state dir)
  and stop.
- `data.extension_loaded` false with a warning: the backend is `chrome`, and branded
  Chrome 137+ ignores `--load-extension`. Offer
  `browser config --backend playwright --json` (needs the user's yes).
- Note `data.extension_name`; the sync checks it.

## Step 3 - Reconnect the browser

Tell the user: "Restart Claude Code, or run `/mcp` and reconnect **jobwise-browser**, so
the browser starts with your extension." Wait until they say it is done.

Then `browser status --json` and check `extension.copy_present` and
`extension.in_launch_args` are true. Open the browser with `browser_navigate` to
`about:blank` and take a `browser_snapshot` to make sure it started.

## Step 4 - Get the backup

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" profile export-extension --json
```

The backup has the format `{"format": "job-autofill-india", "version": 2,
"exported_at", "profile", "qa_bank"}`. Take it from `data` (or `data.backup` if the
command wraps it); check `format` and `version` before going on. It contains only facts
that are not `ai_inferred`. Do not show the whole backup in chat; summarise the counts.

## Step 5 - Sync through the extension's service worker

The sync runs in `browser_run_code_unsafe`. The guard asks the user to approve it,
because it "runs arbitrary code in the page"; explain that first: "Next I will write
your profile and Q&A bank into the extension's storage. You will see a permission
prompt for this one script." The sandbox has no `fs`, so the backup JSON is embedded in
the code.

Replace `BACKUP_JSON` with the backup object (valid JSON, nothing else) and
`EXTENSION_NAME_JSON` with `data.extension_name` from step 2 written as a **JSON string
literal**: the value of `JSON.stringify(name)`, with its surrounding double quotes and
every `"`, `\` and control character escaped (for example `"Job Autofill \"India\""`).
Never paste the raw name between quotes yourself: an extension name is untrusted text and
could otherwise close the string and add code.

```js
async (page) => {
  const BACKUP = BACKUP_JSON;
  const EXPECTED_NAME = EXTENSION_NAME_JSON;
  const isLoader = (w) => w.url().endsWith("/service-worker-loader.js");
  const context = page.context();
  let worker = context.serviceWorkers().find(isLoader);
  if (!worker) {
    worker = await context
      .waitForEvent("serviceworker", { predicate: isLoader, timeout: 10000 })
      .catch(() => null);
  }
  if (!worker) {
    return { ok: false, error: "service worker /service-worker-loader.js not found" };
  }
  return worker.evaluate(async ({ backup, expectedName }) => {
    const manifest = chrome.runtime.getManifest();
    if (manifest.name !== expectedName) {
      return { ok: false, error: `unexpected extension: ${manifest.name}` };
    }
    const norm = (s) => String(s).trim().toLowerCase();
    const empty = (v) => v === undefined || v === null || v === "";
    const current = await chrome.storage.local.get(["jaf_profile", "jaf_qa_bank"]);
    if (current.jaf_qa_bank !== undefined && !Array.isArray(current.jaf_qa_bank)) {
      return { ok: false, error: "jaf_qa_bank is not a list; nothing changed" };
    }
    const bank = (current.jaf_qa_bank || []).map((item) => ({ ...item }));
    let added = 0;
    let merged = 0;
    const conflicts = [];
    for (const item of backup.qa_bank || []) {
      const labels = new Set((item.label_variants || []).map(norm));
      const match = bank.find((e) => (e.label_variants || []).some((l) => labels.has(norm(l))));
      if (!match) {
        bank.push({ ...item });
        added += 1;
        continue;
      }
      merged += 1;
      match.label_variants = [...new Set([...(match.label_variants || []), ...(item.label_variants || [])])];
      for (const [key, value] of Object.entries(item)) {
        if (key === "label_variants") continue;
        if (empty(match[key])) match[key] = value;
        else if (JSON.stringify(match[key]) !== JSON.stringify(value)) {
          conflicts.push({ label: (item.label_variants || [])[0], field: key });
        }
      }
    }
    const profile = { ...(current.jaf_profile || {}) };
    for (const [key, value] of Object.entries(backup.profile || {})) {
      if (!empty(value)) profile[key] = value;
    }
    await chrome.storage.local.set({ jaf_profile: profile, jaf_qa_bank: bank });
    const check = await chrome.storage.local.get(["jaf_profile", "jaf_qa_bank"]);
    const verified = Array.isArray(check.jaf_qa_bank)
      && check.jaf_qa_bank.length === bank.length
      && JSON.stringify(check.jaf_profile) === JSON.stringify(profile);
    return {
      ok: verified, extension: manifest.name, added, merged, conflicts,
      qa_bank_size: check.jaf_qa_bank.length, profile_fields: Object.keys(check.jaf_profile).length,
    };
  }, { backup: BACKUP, expectedName: EXPECTED_NAME });
}
```

What the script does:

1. Finds the service worker whose URL ends with `/service-worker-loader.js` (waits up to
   10 s for it to start).
2. Checks `chrome.runtime.getManifest().name` equals the expected extension name, so it
   never writes into another extension.
3. Reads `jaf_profile` and `jaf_qa_bank` from `chrome.storage.local`.
4. Merges the Q&A bank by `label_variants` overlap (case-insensitive): new questions are
   added; for a matching question the label variants are united and only empty fields
   are filled. Existing answers are never replaced; differences are reported as
   `conflicts`. Profile fields from the backup are written when they have a value.
5. Writes both keys with `chrome.storage.local.set` and reads them back to verify.

## Step 6 - Report

- `ok: true`: "Synced: N questions added, M merged, profile has K fields." List any
  `conflicts` (label and field only) and ask the user which value to keep; change them
  only with the user's yes, in the extension's own UI or a new approved sync.
- Service worker not found: ask the user to open the extension's popup or options page
  once in the jobwise-browser (this wakes the worker), then retry step 5.
- `unexpected extension`: stop. The wrong extension is loaded; re-run step 2.
- Any other error: show it; nothing was written unless the script reached `set`.

Log the result:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" audit log --action extension.sync --target "<extension name>" --approval user --actor skill:add-extension --details "{\"added\": N, \"merged\": M}" --json
```

## Never

- Ask for, store or sync passwords, OTPs or payment details.
- Replace the whole Q&A bank or clear extension storage.
- Load extensions the user did not choose, or download extensions from the web.
- Run the sync script without the user approving the guard prompt.
