# Bundled autofill extension

`job-autofill-india/` is the built (unpacked, Manifest V3) **Job Autofill India**
extension. It ships inside the plugin so `/jobwise:add-extension` can load it into
`jobwise-browser` without a separate download or build.

| | |
|---|---|
| Upstream | https://github.com/manju1807/job-autofill-india |
| Version | 2.0.0 |
| Built from | commit `4b2fe09` (source identical to the `v2.0.0` release commit `2d2a64e`) |
| Build | `npm ci && npm run build` (TypeScript check, then Vite) |
| Licence | MIT, see `job-autofill-india/LICENSE` |

Do not edit the files in `job-autofill-india/` by hand: change the upstream project
and update the bundle instead.

## What it does and may access

- Fills job application forms (Naukri, LinkedIn Easy Apply, Greenhouse, Lever, Workday
  and others) from a profile kept in the browser's `chrome.storage.local`
  (`jaf_profile`, `jaf_qa_bank`, `jaf_resumes`, ...). It never submits a form.
- Permissions: `storage`, `activeTab`, `scripting`, and host access to `<all_urls>`,
  because application forms live on many different sites. Jobwise shows these and asks
  before loading it.
- It makes no network requests of its own.

## Updating the bundle

1. In the upstream repository, at the release you want: `npm ci && npm run build`.
2. Replace the contents of `job-autofill-india/` with the new `dist/` and copy the
   upstream `LICENSE` next to it.
3. Update the version and commit in the table above and add a CHANGELOG entry.
4. Run the tests: `tests/test_bundled_extension.py` checks the manifest and this file.

Users refresh their copy by running `/jobwise:add-extension` again; their extension
data is kept because the copy path and extension ID do not change.
