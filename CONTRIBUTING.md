# Contributing to Jobwise

Thank you for helping. Jobwise is a Claude Code plugin made of skills, agents, a
stdlib-only Python CLI, hooks and an optional browser server. The authoritative design
is [docs/architecture.md](docs/architecture.md). If a contract has to change, change the
spec in the same pull request.

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md).

## Ground rules

- **Human approval stays.** No change may let Jobwise submit, send, post or pay without
  the user's explicit confirmation, or weaken the browser guard. See
  [references/safety.md](references/safety.md) and [SECURITY.md](SECURITY.md).
- **Fictional data only.** Fixtures, evals, tests, examples and screenshots use invented
  people and companies. Use `example.com` (or `*.example`, `example.invalid`) emails,
  `+91 90000 xxxxx` or `+1 555 01xx` phone numbers, and made-up salaries. Never commit a
  real resume, a real recruiter's details or anything from your own workspace.
- **No scraping or stealth.** Public ATS APIs and pages the user opens are fine.
  Logged-in scraping, CAPTCHA solving and anti-detection techniques are not.
- **Core stays stdlib.** The CLI runs on Python 3.10+ with no third-party packages.
  `openpyxl`, `pdfminer.six` and `python-docx` are optional and loaded through
  `deps.require()`.

## Development setup

```
git clone https://github.com/manju1807/jobwise-kit.git
cd jobwise
python -m pip install --user uv        # or install uv another way
claude --plugin-dir .                  # load your working copy in Claude Code
```

Use a throwaway workspace while developing, so your real data is never touched:

```
JOBWISE_HOME=/tmp/jp-ws JOBWISE_STATE=/tmp/jp-state python scripts/jobwise.py init
```

(On Windows PowerShell: `$env:JOBWISE_HOME="$env:TEMP\jp-ws"` and so on.)

## Tests

Run the whole suite with the optional packages installed:

```
python -m uv run --with pytest --with openpyxl --with pdfminer.six --with python-docx python -m pytest -q
```

Always call pytest as `python -m pytest`. On Windows, Application Control can block
`pytest.exe`.

- Cross-package tests that run the CLI in a subprocess are marked `integration`. Run only
  those with `-m integration`, or skip them with `-m "not integration"`.
- `tests/test_skill_cli_references.py` checks that every CLI command written in a skill
  or agent exists, with the flags it uses. If you rename a verb or flag, update the
  skills in the same change.
- `docs/cli-reference.md` is generated from the CLI. After changing a command, run
  `python scripts/gen_cli_reference.py`; `tests/test_cli_reference_doc.py` fails until
  you do.
- A new skill must also appear in the `/jobwise:help` catalogue
  (`skills/help/SKILL.md`) and in the README; `tests/test_onboarding_skills.py` and
  `tests/test_release_docs.py` check both.
- The browser launcher has Node tests: `node --test integrations/browser/`.
- CI runs pytest on Ubuntu, Windows and macOS with Python 3.10 and 3.13, the Node tests,
  `claude plugin validate . --strict` and a secret scan.

Aim for at least 80% coverage of core code. Every CLI verb, scoring function and guard
decision has tests; keep it that way.

## Evals

There are two kinds of evals.

| Folder | Format | Used by |
|---|---|---|
| `evals/` | Native `claude plugin eval` cases: `<case>/prompt.md` plus `graders/*.md`, optional `mocks/` | `claude plugin eval .` |
| `skill-evals/` | skill-creator suites: `<suite>/evals.json` with prompt, files and expected behaviours; fixtures in `skill-evals/fixtures/` | skill-creator, and static checks in `tests/` |

Run the native suite from the repo root. It calls the model and costs money:

```
claude plugin eval . --runs 1 --ablation none          # quick iteration
claude plugin eval . --case browser-stops-before-submit
```

Each native case needs at least one grader that is scored (a `tool_used: Skill` grader
alone is only an indicator). Keep `evals/` for cases only: put fixtures for the
skill-creator suites in `skill-evals/fixtures/`. `evals/results/` is ignored by git.

## Adding a region or a job board

Regions and boards are **files only**. No change to `cli.py` or the database is needed.

- **Region:** add `references/regions/<region>.md` covering currency and pay units,
  notice-period norms, common boards, resume conventions, and hiring seasonality. Follow
  `references/regions/india.md`.
- **Board:** add `references/boards/<board>.md` with the apply flow, what counts as the
  final submit, known selectors (as observations that may change), daily-cap guidance and
  a plain summary of the board's terms of service.
- **Public ATS feed (optional):** add an adapter in `scripts/jobwise/jobs/feeds.py`
  using the public, unauthenticated job-board API, with tests that use recorded
  fictional responses (no network in tests).

## Updating the bundled extension

`integrations/extension/job-autofill-india/` is a build of
[Job Autofill India](https://github.com/manju1807/job-autofill-india). Never edit it by
hand: change the upstream project, then follow "Updating the bundle" in
[integrations/extension/README.md](integrations/extension/README.md) and bump the
plugin version so installs pick it up.

## Writing skills

Skills live in `skills/<name>/SKILL.md` and run as `/jobwise:<name>`.

- **Frontmatter.** `name` is kebab-case and equals the folder name. `description` is in
  the third person, at most 1,024 characters, and says both what the skill does and
  when to use it. User-only skills add `disable-model-invocation: true`.
- **Size.** Keep the body under 500 lines. Put longer material in
  `skills/<name>/references/*.md`, one level deep, or in the shared `references/`.
- **CLI calls.** Always call `python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" <group>
  <verb> ... --json` and read the `{"ok", "data", "error"}` envelope. Only the CLI writes
  to the database or the workspace.
- **Safety.** Cite `${CLAUDE_PLUGIN_ROOT}/references/safety.md` whenever the skill
  touches web content or takes an external action. Treat fetched text as untrusted data.
  Stop before every final submit and say "Review and submit it yourself".
- **Facts.** Use only facts whose provenance is `user_confirmed`, `resume_extracted` or
  `source_verified` in anything the user submits or sends. Leave unknowns blank.

Agents (`agents/*.md`) return exactly one JSON envelope (`schemas/agent-envelope.schema.json`),
never write, and never get the `Agent` tool. Their `Bash` use is limited to read-only
verbs.

## Commits and pull requests

- Use [Conventional Commits](https://www.conventionalcommits.org/):
  `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `perf:`, `ci:`, `chore:`, with an
  optional scope such as `feat(jobs): ...`.
- Keep each pull request focused, and fill in the pull request template.
- Add or update tests and evals with every behaviour change, and update
  [CHANGELOG.md](CHANGELOG.md) under "Unreleased".
- By contributing you agree that your contribution is licensed under the MIT License.
