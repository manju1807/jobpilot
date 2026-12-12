"""PreToolUse guard that keeps secret files and secret environment values out of the chat.

Jobwise never handles passwords (references/safety.md rule 1). This hook backs that rule
for Claude Code's own file and shell tools: Read, Edit, Write, MultiEdit, NotebookEdit,
Grep, Glob, Bash and PowerShell. It denies a call that would read, search, copy, upload,
source or overwrite a secret file, or print the environment or a secret variable.

Scope: the hook runs in every session where the plugin is enabled, not only during job
search work. That is intended: it blocks nothing except secret files and secret values,
which no Jobwise workflow (and no other work done through the plugin) needs to see.

Secret files, matched case-insensitively on Windows and POSIX paths:

* ``.env``, ``.env.*`` and ``.envrc`` (``.env.example``, ``.env.sample`` and
  ``.env.template`` are allowed);
* ``*.pem``, ``*.key``, ``*.p12``, ``*.pfx`` and SSH private keys ``id_rsa*``,
  ``id_dsa*``, ``id_ecdsa*``, ``id_ed25519*`` (a ``.pub`` public key is allowed, except
  inside ``.ssh/``, where everything is denied);
* ``credentials*.json``, ``client_secret*.json``, ``service-account*.json``,
  ``secrets.{yaml,yml,json,toml}``, ``.npmrc``, ``.pypirc``, ``.netrc``, ``_netrc``,
  ``.git-credentials``;
* anything under ``.ssh/``, ``.gnupg/`` or ``.config/gcloud/``, and ``.aws/credentials``;
* browser credential stores: ``Login Data``, ``Cookies``, ``Web Data``, ``Local State``
  under a Chrome, Edge, Chromium, Brave or Jobwise browser profile, and Firefox's
  ``logins.json``, ``cookies.sqlite``, ``key3.db`` and ``key4.db``;
* Jobwise's own approval state: ``autopilot-approval.json``, ``autopilot-session.json``,
  ``autopilot-page.json`` and ``apply-session.json`` (and their temp files). Only the
  Jobwise CLI and hooks write them; a model that could write them could approve an
  Autopilot batch or widen the browser guard for itself.

Grep and Glob are denied when their ``path``, ``glob`` or ``pattern`` targets such files
(``**/.env*``, ``*.pem``) or searches a key folder. A wildcard that also matches ordinary
files (``*.json``, ``*``) is allowed. Searching a whole project folder is allowed even
though it might contain a ``.env``: blocking that would stop normal work.

Shell commands are denied when an argument names a secret file, unless the command only
lists, tests, moves into or deletes it (``ls``, ``Test-Path``, ``rm``, ``cd``,
``git status``/``check-ignore``/``ls-files``/``rm``/``commit``) or only prints literal text
(``echo``, ``printf``, ``Write-Output``; their redirect targets are still checked). They
are also denied when they dump the environment (bare ``env``, ``printenv``, ``set``,
``export``, ``Get-ChildItem env:``, ``[Environment]::GetEnvironmentVariables``,
``os.environ`` or ``process.env`` printed from ``python``/``node``) or print a variable
whose name looks secret (PASSWORD, SECRET, TOKEN, API_KEY, OTP, COOKIE, SESSION...).

Output: the deny JSON when blocked; nothing when allowed. A bug in this hook must not
block the user's normal work, so an internal error prints nothing and one line to stderr,
unless the raw input plainly names a secret file, which is still denied.

This file uses only the standard library and no package-relative imports, so it runs
as ``python secrets_guard.py`` and also imports as ``jobwise.security.secrets_guard``.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping
from fnmatch import fnmatchcase
from typing import Any, TextIO

HOOK_EVENT = "PreToolUse"
DENY = "deny"
REASON_PREFIX = "Jobwise: "
REASON_SUFFIX = (". Secrets stay out of the conversation; the user handles them by hand "
                 "(references/safety.md rule 1).")

FILE_TOOLS = {
    "Read": "file_path", "Edit": "file_path", "Write": "file_path",
    "MultiEdit": "file_path", "NotebookEdit": "notebook_path",
}
SHELL_TOOLS = frozenset({"Bash", "PowerShell"})

# ------------------------------------------------------------------ secret file rules

ENV_FILE = ".env"
ENV_PREFIX = ".env."
ENV_EXTRA = frozenset({".envrc"})
ENV_TEMPLATES = frozenset({".env.example", ".env.sample", ".env.template"})
KEY_EXTENSIONS = (".pem", ".key", ".p12", ".pfx")
SSH_KEY_RE = re.compile(r"^id_(rsa|dsa|ecdsa|ed25519)")
PUBLIC_KEY_SUFFIX = ".pub"
TOKEN_FILES = frozenset({".npmrc", ".pypirc", ".netrc", "_netrc", ".git-credentials"})
JSON_KEY_FILE_RE = re.compile(r"^(credentials|client_secret|service[-_]account).*\.json$")
SECRETS_CONFIG_RE = re.compile(r"^secrets\.(ya?ml|json|toml)$")
KEY_DIRS = frozenset({".ssh", ".gnupg"})
CLOUD_DIR_PAIRS = ((".config", "gcloud"),)
AWS_DIR = ".aws"
AWS_CREDENTIALS = "credentials"
CHROMIUM_STORES = frozenset({"login data", "login data for account", "cookies", "web data", "local state"})
FIREFOX_STORES = frozenset({"logins.json", "cookies.sqlite"})
FIREFOX_KEY_DBS = frozenset({"key3.db", "key4.db"})
CHROMIUM_PART_RE = re.compile(
    r"^(chrome|google-chrome.*|chrome-.*|chromium.*|edge|microsoft-edge.*|msedge.*|brave.*"
    r"|bravesoftware|vivaldi|opera.*|user data|browser-profile|ms-playwright)$"
)
FIREFOX_PART_RE = re.compile(r"^\.?(mozilla|firefox|librewolf|waterfox)$")
PROFILE_ROOT_PARTS = frozenset({"user data", "browser-profile", ".mozilla"})

ENV_KIND = ".env file"
KEY_KIND = "private key or certificate"
TOKEN_KIND = "credential file"
KEY_DIR_KIND = "key folder (.ssh or .gnupg)"
CLOUD_KIND = "cloud credentials"
BROWSER_KIND = "browser password or cookie store"
APPROVAL_KIND = "Jobwise approval state file"
APPROVAL_FILES = ("autopilot-approval.json", "autopilot-session.json", "autopilot-page.json",
                  "apply-session.json")

# A wildcard that matches any of these is too broad to count as aiming at secrets.
ORDINARY_NAMES = (
    "readme.md", "main.py", "index.js", "app.ts", "package.json", "config.yaml", "config.yml",
    "pyproject.toml", "settings.toml", "notes.txt", "data.db", "app.log", ".gitignore",
    ".bashrc", ".eslintrc", "makefile", "config",
)
# What a wildcard is tested against; each one is then checked with its directories.
SECRET_SAMPLES = (
    ".env", ".env.local", ".env.production", ".envrc", "server.pem", "server.key", "cert.p12",
    "cert.pfx", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json",
    "client_secret.json", "service-account.json", "secrets.yaml", "secrets.yml",
    "secrets.json", "secrets.toml", ".npmrc", ".pypirc", ".netrc", "_netrc",
    ".git-credentials", "key3.db", "key4.db", "credentials", *APPROVAL_FILES,
)
WILDCARD_CHARS = frozenset("*?[")
BRACE_RE = re.compile(r"\{([^{}]*)\}")
MAX_BRACE_VARIANTS = 64
DRIVE_RE = re.compile(r"^[a-z]:$")


def path_parts(raw: str) -> list[str]:
    """Casefolded path segments; Windows and POSIX separators both split."""
    text = str(raw).strip().strip("'\"").replace("\\", "/").casefold()
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if parts:
        parts[-1] = windows_name(parts[-1])
    return parts


def windows_name(name: str) -> str:
    """The file Windows opens: ``.env.``, ``.env `` and ``.env::$DATA`` all open ``.env``."""
    if ":" in name and not DRIVE_RE.match(name):
        name = name.split(":", 1)[0]
    return name.rstrip(" .") or name


def dir_kind(parts: list[str]) -> str:
    """Kind of key folder ``parts`` is in (or is), or ""."""
    if any(part in KEY_DIRS for part in parts):
        return KEY_DIR_KIND
    for first, second in CLOUD_DIR_PAIRS:
        if any(parts[i] == first and parts[i + 1] == second for i in range(len(parts) - 1)):
            return CLOUD_KIND
    if len(parts) >= 2 and parts[-2] == AWS_DIR and parts[-1] == AWS_CREDENTIALS:
        return CLOUD_KIND
    return ""


def _is_env_file(name: str) -> bool:
    if name in ENV_TEMPLATES:
        return False
    return name == ENV_FILE or name.startswith(ENV_PREFIX) or name in ENV_EXTRA


def _is_private_key(name: str) -> bool:
    if name.endswith(KEY_EXTENSIONS):
        return True
    return bool(SSH_KEY_RE.match(name)) and not name.endswith(PUBLIC_KEY_SUFFIX)


def _is_token_file(name: str) -> bool:
    return name in TOKEN_FILES or bool(JSON_KEY_FILE_RE.match(name) or SECRETS_CONFIG_RE.match(name))


def _is_browser_store(name: str, parents: list[str], assume_browser: bool) -> bool:
    if name in FIREFOX_KEY_DBS:
        return True
    if name in CHROMIUM_STORES:
        return assume_browser or any(CHROMIUM_PART_RE.match(part) for part in parents)
    if name in FIREFOX_STORES:
        return assume_browser or any(FIREFOX_PART_RE.match(part) for part in parents)
    return False


def _is_approval_state(name: str) -> bool:
    return name in APPROVAL_FILES or name.startswith(tuple(f"{n}." for n in APPROVAL_FILES))


def name_kind(name: str, parents: list[str], assume_browser: bool = False) -> str:
    """Kind of secret file the name (with its parent folders) is, or ""."""
    if _is_approval_state(name):
        return APPROVAL_KIND
    if _is_env_file(name):
        return ENV_KIND
    if _is_private_key(name):
        return KEY_KIND
    if _is_token_file(name):
        return TOKEN_KIND
    if _is_browser_store(name, parents, assume_browser):
        return BROWSER_KIND
    return ""


def parts_kind(parts: list[str], assume_browser: bool = False) -> str:
    """Kind of secret the path segments name, or ""."""
    if not parts:
        return ""
    return dir_kind(parts) or name_kind(parts[-1], parts[:-1], assume_browser)


def path_kind(raw: str, cwd: str = "") -> str:
    """Kind of secret file at ``raw`` (relative paths also checked under ``cwd``), or ""."""
    parts = path_parts(raw)
    kind = parts_kind(parts)
    if kind or not cwd or is_absolute(raw):
        return kind
    return parts_kind(path_parts(cwd) + parts)


def is_absolute(raw: str) -> bool:
    text = str(raw).strip().strip("'\"").replace("\\", "/")
    return text.startswith(("/", "~")) or bool(re.match(r"^[A-Za-z]:/", text))


# --------------------------------------------------------------------- wildcards


def has_wildcard(text: str) -> bool:
    return any(ch in WILDCARD_CHARS for ch in text)


def expand_braces(pattern: str) -> list[str]:
    """``*.{pem,key}`` -> ``*.pem``, ``*.key`` (bounded, innermost braces first)."""
    variants, done = [pattern], []
    while variants and len(done) + len(variants) <= MAX_BRACE_VARIANTS:
        current = variants.pop()
        match = BRACE_RE.search(current)
        if not match:
            done.append(current)
            continue
        head, tail = current[: match.start()], current[match.end():]
        variants.extend(head + option + tail for option in match.group(1).split(","))
    return done + variants


def wildcard_name_kind(final: str, dirs: list[str]) -> str:
    """Kind of secret a wildcard file name aims at, or "" when it is generic."""
    if any(fnmatchcase(name, final) for name in ORDINARY_NAMES):
        return ""
    for sample in SECRET_SAMPLES:
        if fnmatchcase(sample, final):
            kind = parts_kind(dirs + [sample])
            if kind:
                return kind
    return ""


def glob_kind(pattern: str) -> str:
    """Kind of secret file a glob pattern targets, or ""."""
    for variant in expand_braces(str(pattern)):
        parts = path_parts(variant)
        if not parts:
            continue
        dirs = [part for part in parts[:-1] if not has_wildcard(part)]
        wild_dirs = len(dirs) < len(parts) - 1
        final = parts[-1]
        if has_wildcard(final):
            kind = dir_kind(dirs) or wildcard_name_kind(final, dirs)
        else:
            kind = parts_kind(dirs + [final], assume_browser=wild_dirs)
        if kind:
            return kind
    return ""


def search_root_kind(path: str, cwd: str = "") -> str:
    """Kind of secret a Grep/Glob root folder holds or is, or ""."""
    kind = path_kind(path, cwd)
    if kind:
        return kind
    parts = path_parts(path)
    if AWS_DIR in parts:
        return CLOUD_KIND
    if any(part in PROFILE_ROOT_PARTS for part in parts) or ("firefox" in parts and "profiles" in parts):
        return BROWSER_KIND
    return ""


# ---------------------------------------------------------------------- tool rules


def file_tool_reason(tool: str, tool_input: Mapping[str, Any], cwd: str) -> str:
    path = tool_input.get(FILE_TOOLS[tool])
    kind = path_kind(path, cwd) if isinstance(path, str) else ""
    return f"{tool} blocked on a {kind}" if kind else ""


def glob_tool_reason(tool_input: Mapping[str, Any], cwd: str) -> str:
    root = _text(tool_input.get("path"))
    pattern = _text(tool_input.get("pattern"))
    kind = (search_root_kind(root, cwd) if root else "") or (glob_kind(pattern) if pattern else "")
    if not kind and root and pattern:
        kind = glob_kind(f"{root}/{pattern}")
    return f"Glob blocked: it targets a {kind}" if kind else ""


def grep_tool_reason(tool_input: Mapping[str, Any], cwd: str) -> str:
    root = _text(tool_input.get("path"))
    file_glob = _text(tool_input.get("glob"))
    kind = (search_root_kind(root, cwd) if root else "") or (glob_kind(file_glob) if file_glob else "")
    return f"Grep blocked: it searches a {kind}" if kind else ""


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


# --------------------------------------------------------------------- shell rules

SECRET_VAR_RE = re.compile(
    r"PASSWORD|PASSWD|PASSPHRASE|PASS(?![A-Z])|SECRET|API_?KEY|PRIVATE_?KEY|CREDENTIAL"
    r"|COOKIE|SESSION(?!NAME)|TOKENS?(?![A-Z])|(?<![A-Z])T?OTP(?![A-Z])"
)
SEGMENT_SPLIT_RE = re.compile(r"\|\||&&|\$\(|[;&|\n`()]")
FRAGMENT_SPLIT_RE = re.compile(r"[\s'\"`()=,;:<>|&@]+")
QUOTED_RE = re.compile(r"'([^']+)'|\"([^\"]+)\"")
REDIRECT_RE = re.compile(r"(?<!<)(?:\d?>>?|<)(?!<)\s*([^\s;&|<>]+)")
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HEREDOC_RE = re.compile(r"(?<!<)<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
LITERAL_HEREDOC_RE = re.compile(r"\bcat\s*<<")
VAR_REF_RE = re.compile(r"\$\{?(?:env:)?([A-Za-z_][A-Za-z0-9_]*)|%([A-Za-z_][A-Za-z0-9_]*)%", re.IGNORECASE)
ENV_DRIVE_RE = re.compile(r"(?<![\w$])env:[\\/]?([A-Za-z_][A-Za-z0-9_]*)?\*?", re.IGNORECASE)
GET_ENV_ALL_RE = re.compile(r"\[(?:system\.)?environment\]::getenvironmentvariables\b", re.IGNORECASE)
GET_ENV_ONE_RE = re.compile(r"getenvironmentvariable\s*\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)
PYTHON_RE = re.compile(r"(?<![\w.-])(python[\d.]*|py)(\.exe)?(?![\w-])", re.IGNORECASE)
PY_ENV_ALL_RE = re.compile(r"os\.environ(?!\s*(\[|\.get\s*\())")
PY_ENV_ONE_RE = re.compile(r"(?:os\.environ\s*\[\s*|os\.environ\.get\s*\(\s*|os\.getenv\s*\(\s*)['\"](\w+)")
NODE_RE = re.compile(r"(?<![\w.-])(node|deno|bun)(\.exe)?(?![\w-])", re.IGNORECASE)
NODE_ENV_ALL_RE = re.compile(r"process\.env(?!\s*(\.|\[))")
NODE_ENV_ONE_RE = re.compile(r"process\.env(?:\.|\[\s*['\"])(\w+)")

WRAPPERS = frozenset({
    "sudo", "command", "builtin", "exec", "nohup", "time", "cmd", "/c", "/k", "bash", "sh",
    "zsh", "pwsh", "powershell", "-c", "-command", "-noprofile", "-nologo", "-noninteractive",
})
LISTING_COMMANDS = frozenset({
    "ls", "dir", "ll", "stat", "test", "[", "[[", "test-path", "rm", "del", "erase", "rmdir",
    "remove-item", "ri", "touch", "chmod", "chown", "icacls", "attrib", "file", "which",
    "where", "get-command", "cd", "pushd", "set-location", "sl", "get-childitem", "gci",
})
GIT_SAFE_SUBCOMMANDS = frozenset({"status", "check-ignore", "ls-files", "rm", "commit"})
CD_COMMANDS = frozenset({"cd", "pushd", "set-location", "sl", "chdir"})
TEXT_COMMANDS = frozenset({"echo", "echo.", "printf", "print", "write-output", "write-host", "write"})
ENV_DRIVE_COMMANDS = frozenset({
    "get-childitem", "gci", "ls", "dir", "get-item", "gi", "get-content", "gc", "cat", "type",
})
ENV_DUMP_COMMANDS = frozenset({"export", "declare", "typeset"})
ENV_DUMP_FLAGS = frozenset({"-p", "-x", "-px", "-xp"})
ENV_OPTIONS_WITH_ARG = frozenset({"-u", "--unset", "-c", "--chdir", "-s", "--split-string"})

DUMP_REASON = "shell command blocked: it would print the environment, which can hold passwords and tokens"
VAR_REASON = "shell command blocked: it would print a secret environment variable"


def is_secret_var(name: str) -> bool:
    return bool(SECRET_VAR_RE.search(str(name).upper()))


def drop_literal_heredocs(command: str) -> str:
    """Remove the body of ``cat <<EOF`` heredocs (commit messages, notes): it is text, not
    a command. Heredocs fed to anything else (``python - <<EOF``) are kept and checked."""
    lines, kept, index = command.split("\n"), [], 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        match = HEREDOC_RE.search(line)
        if not match:
            continue
        end = index
        while end < len(lines) and lines[end].strip() != match.group(2):
            end += 1
        literal = LITERAL_HEREDOC_RE.search(line) and "|" not in line[match.end():]
        if literal:
            index = end + 1
    return "\n".join(kept)


def command_words(segment: str) -> list[str]:
    """Words of one simple command, without leading assignments and wrappers like sudo."""
    words = [word.strip("'\"") for word in segment.split()]
    index = 0
    while index < len(words) and (ASSIGNMENT_RE.match(words[index]) or words[index].lower() in WRAPPERS):
        index += 1
    return [word for word in words[index:] if word]


def command_name(word: str) -> str:
    name = re.split(r"[\\/]", word)[-1].lower()
    return re.sub(r"\.(exe|cmd|bat)$", "", name)


def fragment_kind(fragment: str, cwd_parts: list[str]) -> str:
    if has_wildcard(fragment):
        return glob_kind(fragment)
    parts = path_parts(fragment)
    kind = parts_kind(parts)
    if kind or not cwd_parts or is_absolute(fragment):
        return kind
    return dir_kind(cwd_parts + parts)


def text_kind(text: str, cwd_parts: list[str]) -> str:
    """Kind of the first secret file named anywhere in ``text``, or ""."""
    quoted = [single or double for single, double in QUOTED_RE.findall(text)]
    for fragment in [*quoted, *FRAGMENT_SPLIT_RE.split(text)]:
        if fragment and not fragment.startswith("-"):
            kind = fragment_kind(fragment, cwd_parts)
            if kind:
                return kind
    return ""


def _only_inspects(words: list[str]) -> bool:
    """True for commands that list, test, move into, delete or print literal text."""
    name = command_name(words[0])
    if name in LISTING_COMMANDS or name in TEXT_COMMANDS:
        return True
    return name == "git" and len(words) > 1 and words[1].lower() in GIT_SAFE_SUBCOMMANDS


def segment_file_kind(segment: str, cwd_parts: list[str]) -> str:
    words = command_words(segment)
    if words and _only_inspects(words):
        targets = " ".join(REDIRECT_RE.findall(segment))
        return text_kind(targets, cwd_parts)
    return text_kind(segment, cwd_parts)


def _bare_env(words: list[str]) -> bool:
    """``env`` (with only options or assignments) prints every variable."""
    index = 1
    while index < len(words):
        word = words[index]
        if word.lower() in ENV_OPTIONS_WITH_ARG:
            index += 2
        elif word.startswith("-") or ASSIGNMENT_RE.match(word):
            index += 1
        else:
            return False
    return True


def segment_env_reason(words: list[str]) -> str:
    """Why one simple command dumps the environment or prints a secret variable, or ""."""
    if not words:
        return ""
    name, args = command_name(words[0]), words[1:]
    plain_args = [arg for arg in args if not arg.startswith("-")]
    if name == "env" and _bare_env(words):
        return DUMP_REASON
    if name == "printenv":
        if not plain_args:
            return DUMP_REASON
        return VAR_REASON if any(is_secret_var(arg) for arg in plain_args) else ""
    if name == "set" and not args:
        return DUMP_REASON
    if name == "set" and len(args) == 1 and "=" not in args[0] and is_secret_var(args[0]):
        return VAR_REASON
    if name in ENV_DUMP_COMMANDS and all(arg.lower() in ENV_DUMP_FLAGS for arg in args):
        return DUMP_REASON
    return env_drive_reason(name, args) or printed_var_reason(name, words)


def env_drive_reason(name: str, args: list[str]) -> str:
    """PowerShell ``Get-ChildItem env:`` (all variables) or ``Get-Item env:TOKEN``."""
    if name not in ENV_DRIVE_COMMANDS:
        return ""
    for arg in args:
        match = ENV_DRIVE_RE.fullmatch(arg.strip("'\""))
        if match:
            variable = match.group(1)
            if not variable:
                return DUMP_REASON
            if is_secret_var(variable):
                return VAR_REASON
    return ""


def printed_var_reason(name: str, words: list[str]) -> str:
    """``echo $API_KEY``, ``Write-Output $env:TOKEN`` or a bare ``$env:TOKEN`` line."""
    assignment = len(words) > 1 and words[1].startswith("=")
    printing = name in TEXT_COMMANDS or (words[0].startswith(("$", "%")) and not assignment)
    if not printing:
        return ""
    for match in VAR_REF_RE.finditer(" ".join(words)):
        if is_secret_var(match.group(1) or match.group(2)):
            return VAR_REASON
    return ""


def code_env_reason(command: str) -> str:
    """Environment printed from inline Python or Node code, or the .NET API."""
    if GET_ENV_ALL_RE.search(command):
        return DUMP_REASON
    if any(is_secret_var(name) for name in GET_ENV_ONE_RE.findall(command)):
        return VAR_REASON
    if PYTHON_RE.search(command):
        if PY_ENV_ALL_RE.search(command):
            return DUMP_REASON
        if any(is_secret_var(name) for name in PY_ENV_ONE_RE.findall(command)):
            return VAR_REASON
    if NODE_RE.search(command):
        if NODE_ENV_ALL_RE.search(command):
            return DUMP_REASON
        if any(is_secret_var(name) for name in NODE_ENV_ONE_RE.findall(command)):
            return VAR_REASON
    return ""


def shell_reason(command: str, cwd: str = "") -> str:
    """Why a shell command is denied, or ""."""
    text = drop_literal_heredocs(command)
    reason = code_env_reason(text)
    if reason:
        return reason
    cwd_parts = path_parts(cwd) if cwd else []
    for segment in (part.strip() for part in SEGMENT_SPLIT_RE.split(text)):
        if not segment:
            continue
        words = command_words(segment)
        reason = segment_env_reason(words)
        if reason:
            return reason
        kind = segment_file_kind(segment, cwd_parts)
        if kind:
            return f"shell command blocked: it would read or change a {kind}"
        cwd_parts = next_cwd(words, cwd_parts)
    return ""


def next_cwd(words: list[str], cwd_parts: list[str]) -> list[str]:
    """Follow ``cd``/``Set-Location`` so ``cd ~/.aws && cat credentials`` is caught."""
    if len(words) < 2 or command_name(words[0]) not in CD_COMMANDS:
        return cwd_parts
    target = words[-1]
    return path_parts(target) if is_absolute(target) else cwd_parts + path_parts(target)


# ------------------------------------------------------------------------ decisions


def deny_output(reason: str) -> dict:
    """The hook JSON that makes Claude Code refuse the tool call."""
    return {
        "hookSpecificOutput": {
            "hookEventName": HOOK_EVENT,
            "permissionDecision": DENY,
            "permissionDecisionReason": REASON_PREFIX + reason + REASON_SUFFIX,
        }
    }


def tool_reason(tool: str, tool_input: Mapping[str, Any], cwd: str) -> str:
    """Why this tool call is denied, or "" when it is allowed."""
    if tool in FILE_TOOLS:
        return file_tool_reason(tool, tool_input, cwd)
    if tool == "Glob":
        return glob_tool_reason(tool_input, cwd)
    if tool == "Grep":
        return grep_tool_reason(tool_input, cwd)
    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        return shell_reason(command, cwd) if isinstance(command, str) else ""
    return ""


def decide(payload: Any) -> dict | None:
    """The deny JSON for a PreToolUse payload, or None to stay out of the way."""
    if not isinstance(payload, Mapping):
        return None
    tool = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(tool_input, Mapping):
        return None
    reason = tool_reason(tool, tool_input, _text(payload.get("cwd")))
    return deny_output(reason) if reason else None


def fallback_decision(raw: str) -> dict | None:
    """After an internal error: deny only when the raw input plainly names a secret file."""
    try:
        text = str(raw).replace("\\\\", "/")
        if any(parts_kind(path_parts(fragment)) for fragment in FRAGMENT_SPLIT_RE.split(text) if fragment):
            return deny_output("blocked a tool call that names a secret file")
    except Exception:  # noqa: BLE001 - the fallback itself must never block by accident
        return None
    return None


def evaluate(raw: str, on_error: Callable[[str], None]) -> dict | None:
    try:
        return decide(json.loads(raw))
    except Exception as exc:  # noqa: BLE001 - a bug here must not block normal work
        on_error(f"Jobwise secrets guard skipped this call after an internal error ({type(exc).__name__})")
        return fallback_decision(raw)


def main(stdin: TextIO | None = None, stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    """Hook entry point. Always exits 0; prints the deny JSON or nothing."""
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    try:
        raw = stdin.read()
    except Exception as exc:  # noqa: BLE001
        stderr.write(f"Jobwise secrets guard could not read the hook input ({type(exc).__name__})\n")
        return 0
    result = evaluate(raw, lambda note: stderr.write(note + "\n"))
    if result:
        stdout.write(json.dumps(result, ensure_ascii=True) + "\n")
        stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
