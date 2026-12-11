# Installing Jobwise

Jobwise is a Claude Code plugin. Its core is a Python command-line tool that uses only
the standard library. Optional parts need `uv` (for xlsx, PDF and docx files) and
Node.js (for the browser).

## 1. Requirements

| Need | Version | Required? | Used for |
|---|---|---|---|
| Claude Code | recent release | yes | running the plugin |
| Python | 3.10 or newer | yes | the `jobwise` CLI, the browser guard hook |
| uv | any recent | no | installs `openpyxl`, `pdfminer.six` and `python-docx` on demand |
| Node.js with `npx` | 18 or newer (20+ recommended) | no | the `jobwise-browser` (Playwright MCP) and the hook runner |

When the CLI needs an optional package that is missing, it re-runs itself with
`uv run --with <package>` if uv is available. Without uv it exits with code 3 and the
message `missing optional dependency X: run 'pip install X' or install uv`.

## 2. Install the plugin

In a Claude Code session:

```
/plugin marketplace add manju1807/jobwise-kit
/plugin install jobwise@jobwise-kit
```

From your shell you can use
`claude plugin marketplace add manju1807/jobwise-kit` and then
`claude plugin install jobwise@jobwise-kit`. Run `/reload-plugins` or start a new session
if the `/jobwise:` skills do not appear.

To work on a local clone instead, start Claude Code with the plugin directory:

```
claude --plugin-dir /path/to/jobwise
```

Then run `/jobwise:setup` and `/jobwise:doctor`.

## 3. Per-OS notes

### Windows

- **Python launcher.** If `python` opens the Microsoft Store or is not found, use the
  launcher: `py -3 --version`. The skills try `python`, then `py -3`. The hook runner
  (`hooks/run-python.mjs`) tries `JOBWISE_PYTHON`, then `py -3`, `python` and
  `python3`. To force one interpreter, set `JOBWISE_PYTHON` to its full path.
- **uv through pip.** If you cannot run the uv installer, install uv as a Python
  package and call it as a module:

  ```
  py -3 -m pip install --user uv
  py -3 -m uv --version
  ```

  Jobwise finds `uv` on `PATH` or as `python -m uv`.
- **App Control or Smart App Control blocks `pytest.exe`.** Windows Application Control
  (WDAC) and Smart App Control can block console scripts such as `pytest.exe` that
  pip or uv generate. Run the tools as modules instead: `python -m pytest`,
  `python -m uv`. Contributors should always use the command in
  [CONTRIBUTING.md](../CONTRIBUTING.md), which never calls `pytest.exe`.
- **Paths with spaces.** Quote workspace paths: `--workspace "C:\Job Search\Jobwise"`.
- **Excel locks files.** If the tracker xlsx is open in Excel, `app export` writes
  `<name> (updated <timestamp>).xlsx` next to it and exits with code 5. Close Excel and
  export again to replace the main file.

### macOS

- Use `python3`. The system Python on older macOS versions can be too old; install 3.10+
  from python.org or with Homebrew (`brew install python`).
- Install uv with `brew install uv` or `python3 -m pip install --user uv`.
- The first browser start may ask you to allow Chromium in System Settings > Privacy &
  Security.

### Linux

- Use `python3` (3.10+). On Debian and Ubuntu, `sudo apt install python3 python3-venv`.
- Install uv with your package manager or `python3 -m pip install --user uv`.
- Playwright's Chromium needs system libraries. If the browser fails to start, run
  `npx playwright install-deps chromium` once (it uses sudo).
- A desktop session is required: the browser is never headless.

## 4. Browser (optional)

The plugin's `.mcp.json` starts `jobwise-browser` through
`node integrations/browser/launch.mjs`, which runs a pinned `@playwright/mcp` with `npx`.
The first start downloads that package. Install the Chromium build it expects, once:

```
npx -y @playwright/mcp@0.0.87 install-browser chromium
```

Then run `/jobwise:add-extension` to load the built-in Job Autofill India autofill
extension, reconnect `jobwise-browser` with `/mcp`, and sign in to the job sites you
use, by hand, in the window that opens. See
[integrations.md](integrations.md).

## 5. Check the installation

Run `/jobwise:doctor`. It checks Python, uv, Node.js and npx, the workspace, database
migrations, config, daily caps, the extension and the browser config, and prints a fix
for each problem. The same check from a shell:

```
python scripts/jobwise.py doctor
```

## 6. Update and uninstall

- Update with `/plugin` (Installed tab, **Update now**) or
  `claude plugin update jobwise@jobwise-kit`.
- Uninstalling the plugin does not delete your data. To remove it, run
  `python scripts/jobwise.py delete-all --yes` first (add `--include-state` to also
  remove `~/.jobwise`), or delete the workspace and state folders yourself.
