# Foundation API (for package builders)

Import from `scripts/jobpilot/`. Run tests with `python -m uv run --with pytest python -m pytest -q`. On this machine, `pytest.exe` is blocked by Windows Application Control, so always run `python -m pytest`.

## CLI handler contract
- Each `commands/<group>.py` exposes `register(subparsers)`. Use `cli.group_parser(subparsers, name, help_text) -> (parser, verbs)`, then `verb_parser.set_defaults(func=handler)`.
- `handler(args)` returns plain data (dict/list) or `output.Result`. Raise `output.CliError` subclasses for errors.
- Never define `--json` or `--workspace`. `cli` strips them before parsing. Read `args.json` if you need it.

## output
- Exit codes: `EXIT_OK=0`, `EXIT_USAGE=1`, `EXIT_VALIDATION=2`, `EXIT_MISSING_DEPENDENCY=3`, `EXIT_NOT_INITIALISED=4`, `EXIT_LOCKED=5`.
- `CliError(message, *, data=None, exit_code=None)` and its subclasses `UsageError`, `ValidationError`, `MissingDependencyError`, `NotInitialisedError`, `LockedFileError`.
- `Result(data=None, text=None, error=None, exit_code=0)` (frozen).
- Functions:
  - `envelope(ok, data=None, error=None)`
  - `emit(result, *, as_json, stream=None)`
  - `emit_error(error, *, as_json)`
  - `render_human(data, indent=0)`
  - `to_json(value, *, indent=2)`
  - `say(args, text)`

## paths
- Directories and files: `workspace_dir(override=None)`, `state_dir()`, `db_path(workspace=None)`, `audit_log_path(workspace=None)`, `config_path()`, `plugin_root()`.
- Config: `load_config()` (merged with defaults), `read_config_file()`, `save_config(config)`.
- Helpers: `expand(value)`, `set_workspace_override(value)`, `workspace_source()`.
- Constants: `CONFIG_DEFAULTS`, `WORKSPACE_DIRS`, `WORKSPACE_ENV`, `STATE_ENV`.

## db
- Main functions:
  - `connect(workspace=None, *, create=False, migrate_schema=True)` returns rows as `sqlite3.Row`.
  - `insert(table, values, *, conn=None) -> id`
  - `update(table, row_id, values, *, conn=None) -> rows_changed`
  - `get(table, row_id, *, conn=None) -> dict | None`
  - `query(sql, params=(), *, conn=None) -> list[dict]`
- Automatic behaviour:
  - dicts and lists are stored as JSON;
  - bools are stored as 0/1;
  - `created_at` and `updated_at` are filled in automatically;
  - constraint and foreign-key failures raise `ValidationError`.
- Helpers: `utc_now()`, `loads(value, default=None)`, `migrate(conn)`, `schema_version(conn)`, `pending_migrations(conn)`, `latest_version()`, `table_names(conn)`, `columns(conn, table)`.
- A new table or column means a NEW migration file. Coordinate in your final report, and never edit `001_init.sql`.

## audit
- `log(action, target=None, *, actor="user", approval="n/a", result="ok", details=None, conn=None) -> id`
- `actor` is one of `user`, `hook`, `skill:<name>` or `agent:<name>`.
- `list_events(limit=50, *, conn=None)`

## deps
- `require(name, pip_name=None) -> module`. Call it BEFORE any write or stdin read, because a missing module re-runs the whole command under uv.
- Also: `find_uv()`, `missing_message(pip_name)`.

## schema
- `validate(instance, schema)`, `validate_named(instance, name) -> list[str]`, `assert_valid(instance, name)`, `load_schema(name)`, `schema_names()`.
- Profile document shape: `{version, facts:[{key, value, provenance, source, ...}]}`.
- Documents use the keys `matched`, `missing`, `evidence` and `scam_reasons`. The database columns add a `_json` suffix.

## scoring.jdmatch
- `score(resume_text, jd) -> {score|None, earned_weight, total_weight, weights, terms[{term,type,weight,m,where}], matched[], missing[]}`
- `score` is None when the JD has no terms (job-fit then treats it as 50).
- `extract_terms(jd_text) -> {title, required, preferred, education, soft}`
- Also: `canonical(term)`, `count_term(term, text)`, `split_resume(text)`, `degree_level(text)`, `title_core(title)`, `load_synonyms()`, `WEIGHTS`.

## Test fixtures (tests/conftest.py)
- `jp_env`: isolated workspace and state dir.
- `cli`: runs the CLI in-process.
- `cli_subprocess`.
- `initialised`.
- `CliResult(code, out, err).json`.
- Constants: `REPO_ROOT`, `ENTRY`.
- Marker: `integration`.
