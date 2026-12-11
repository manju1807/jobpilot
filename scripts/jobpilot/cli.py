"""argparse root for `python scripts/jobpilot.py <group> <verb>`.

Every module in jobpilot/commands/ that exposes `register(subparsers)` is imported
and registered, so adding a command group never edits this file.

Command contract for package authors:
* `register(subparsers)` adds parsers and sets ``func=handler`` on each leaf parser.
* `handler(args)` returns JSON-serialisable data or an `output.Result`, and raises
  `output.CliError` subclasses for failures (exit codes in architecture.md section 10).
* `--json` and `--workspace` are global and may appear anywhere on the command line;
  command modules must not define them.
"""

from __future__ import annotations

import argparse
import importlib
import os
import pkgutil
import sqlite3
import sys
from typing import Sequence

from . import __version__, commands, output, paths

DEBUG_ENV = "JOBPILOT_DEBUG"


class Parser(argparse.ArgumentParser):
    """ArgumentParser that raises UsageError (exit 1) instead of exiting with 2."""

    def error(self, message: str):  # type: ignore[override]
        raise output.UsageError(f"{self.prog}: {message}")


def discover_command_modules() -> list:
    """Import every commands/*.py module that exposes register()."""
    modules = []
    for info in sorted(pkgutil.iter_modules(commands.__path__), key=lambda item: item.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{commands.__name__}.{info.name}")
        if callable(getattr(module, "register", None)):
            modules.append(module)
    return modules


def build_parser() -> Parser:
    parser = Parser(
        prog="jobpilot",
        description="JobPilot: local-first, human-approved job-search copilot.",
    )
    parser.add_argument("--version", action="version", version=f"jobpilot {__version__}")
    parser.add_argument("--json", action="store_true", help="machine output envelope")
    parser.add_argument("--workspace", metavar="DIR", help="workspace folder (overrides JOBPILOT_HOME)")
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")
    for module in discover_command_modules():
        module.register(subparsers)
    return parser


def extract_global_flags(argv: Sequence[str]) -> tuple[list[str], bool, str | None]:
    """Pull --json and --workspace out of argv wherever they appear (before `--`)."""
    rest: list[str] = []
    as_json = False
    workspace = None
    items = list(argv)
    index = 0
    while index < len(items):
        item = items[index]
        if item == "--":
            rest.extend(items[index:])
            break
        if item == "--json":
            as_json = True
        elif item == "--workspace":
            if index + 1 >= len(items) or items[index + 1].startswith("--"):
                raise output.UsageError("--workspace needs a folder")
            workspace = items[index + 1]
            index += 1
        elif item.startswith("--workspace="):
            workspace = item.split("=", 1)[1]
        else:
            rest.append(item)
        index += 1
    return rest, as_json, workspace


def _reconfigure(stream) -> None:
    """Switch a text stream to UTF-8 with replacement; leave other streams alone."""
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return  # not a TextIOWrapper (a test capture buffer, a pipe wrapper, None)
    try:
        reconfigure(encoding="utf-8", errors="replace")
    except (ValueError, OSError, AttributeError, TypeError):
        pass  # stream already has data buffered or is closed: keep its encoding


def _configure_streams() -> None:
    """UTF-8 for stdin, stdout and stderr, so a Windows code page never breaks I/O."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        _reconfigure(stream)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""
    _configure_streams()
    raw = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in raw
    try:
        rest, as_json, workspace = extract_global_flags(raw)
        if workspace is not None and not workspace.strip():
            raise output.UsageError("--workspace needs a folder")
        paths.set_workspace_override(workspace)
        return _dispatch(rest, as_json, workspace)
    except output.CliError as error:
        return output.emit_error(error, as_json=as_json)
    finally:
        paths.set_workspace_override(None)


def _dispatch(rest: list[str], as_json: bool, workspace: str | None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(rest)
    except SystemExit as stop:  # --help and --version
        return int(stop.code or 0)
    args.json = as_json
    args.workspace = workspace
    handler = getattr(args, "func", None)
    if handler is None:
        target = getattr(args, "_group_parser", None) or parser
        target.print_help(sys.stderr if as_json else sys.stdout)
        raise output.UsageError("missing command")
    try:
        result = handler(args)
    except output.CliError:
        raise
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc).lower():
            raise output.LockedFileError(f"database is locked: {exc}") from exc
        return _internal_error(exc, as_json)
    except PermissionError as exc:
        raise output.LockedFileError(f"file is locked or not writable: {exc.filename}") from exc
    except Exception as exc:  # noqa: BLE001 - last-resort envelope for unexpected errors
        return _internal_error(exc, as_json)
    return output.emit(result, as_json=as_json)


def _internal_error(exc: Exception, as_json: bool) -> int:
    if os.environ.get(DEBUG_ENV):
        raise exc
    error = output.CliError(f"internal error: {type(exc).__name__}: {exc}")
    return output.emit_error(error, as_json=as_json)


def group_parser(subparsers, name: str, help_text: str) -> tuple[argparse.ArgumentParser, object]:
    """Add a command group (e.g. `config`) and return (parser, its verb subparsers).

    Running the group without a verb prints the group's help and exits with code 1.
    """
    parser = subparsers.add_parser(name, help=help_text, description=help_text)
    parser.set_defaults(_group_parser=parser)
    verbs = parser.add_subparsers(dest=f"{name}_verb", metavar="<verb>")
    return parser, verbs
