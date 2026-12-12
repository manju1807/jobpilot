#!/usr/bin/env node
// Runs a Jobwise Python hook with whichever Python 3 is installed.
//
// Why Node: hooks.json uses exec form ("command": "node", "args": [...]) so no shell is
// involved on any platform (Git Bash, sh and PowerShell all quote paths differently).
// The browser MCP servers these hooks guard run on Node, so Node is present when the
// hooks matter.
//
// Usage: node run-python.mjs guard|secrets|audit|session|prompt   (hook JSON on stdin)
//
// Python is chosen from JOBWISE_PYTHON, then `py -3`, `python`, `python3` on Windows,
// or `python3`, `python` elsewhere. A candidate that is missing (ENOENT), is the Windows
// Store stub (exit 9009), times out (8 s) or exits non-zero is skipped.
//
// Safety:
// * Children run with cwd set to the plugin root, never the project folder, and with
//   NoDefaultCurrentDirectoryInExePath=1, so a python.exe planted in the project is not
//   picked up. Python runs with -E -s (ignore PYTHON* variables and user site-packages).
// * The guard must print one JSON object. Empty or non-JSON output, no working Python,
//   or any exception in this runner gives an "ask" decision: it never allows by default.
// * The secrets guard (Read, Edit, Write, Grep, Glob, Bash...) prints a deny JSON or
//   nothing. It runs on ordinary tool calls in every session, so when it cannot run the
//   runner prints nothing: a broken Python must not block the user's normal work.

import { spawnSync } from "node:child_process";
import { readFileSync, realpathSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const PLUGIN_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const JOBWISE_DIR = join(PLUGIN_ROOT, "scripts", "jobwise");
const SCRIPTS = {
  guard: join("security", "guard.py"),
  secrets: join("security", "secrets_guard.py"),
  audit: join("security", "audit_hook.py"),
  session: join("hooks", "session_note.py"),
  prompt: join("hooks", "approval_prompt.py"),
};
export const CANDIDATE_TIMEOUT_MS = 8000;
const PYTHON_FLAGS = ["-E", "-s"];

export function pythonCandidates(env = process.env, platform = process.platform) {
  if (env.JOBWISE_PYTHON && env.JOBWISE_PYTHON.trim()) {
    return [[env.JOBWISE_PYTHON.trim()]];
  }
  if (platform === "win32") {
    return [["py", "-3"], ["python"], ["python3"]];
  }
  return [["python3"], ["python"]];
}

export function failClosed(reason) {
  return JSON.stringify({
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "ask",
      permissionDecisionReason: `Jobwise: ${reason}; asking to be safe`,
    },
  });
}

// The guard's stdout passes through only when it is exactly one JSON object.
export function guardOutput(stdout) {
  const text = String(stdout ?? "").trim();
  try {
    const value = JSON.parse(text);
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      return JSON.stringify(value);
    }
  } catch {
    // fall through to ask
  }
  return failClosed("the browser safety guard gave no readable decision");
}

// The secrets guard's stdout passes through only when it is one JSON object; anything
// else (including an empty allow) prints nothing.
export function secretsOutput(stdout) {
  const text = String(stdout ?? "").trim();
  if (!text) {
    return "";
  }
  try {
    const value = JSON.parse(text);
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      return JSON.stringify(value) + "\n";
    }
  } catch {
    // fall through to no decision
  }
  return "";
}

export function hookOutput(mode, stdout) {
  if (mode === "guard") {
    return guardOutput(stdout) + "\n";
  }
  if (mode === "secrets") {
    return secretsOutput(stdout);
  }
  return String(stdout ?? "");
}

export function childEnv(env = process.env) {
  return { ...env, NoDefaultCurrentDirectoryInExePath: "1" };
}

export function spawnOptions(input, env = process.env) {
  return {
    input,
    cwd: PLUGIN_ROOT,
    env: childEnv(env),
    stdio: ["pipe", "pipe", "pipe"],
    timeout: CANDIDATE_TIMEOUT_MS,
    windowsHide: true,
  };
}

function readStdin() {
  try {
    return readFileSync(0);
  } catch {
    return Buffer.alloc(0);
  }
}

function runWith(candidate, script, input) {
  const [command, ...prefix] = candidate;
  return spawnSync(command, [...prefix, ...PYTHON_FLAGS, script], spawnOptions(input));
}

function runHook(mode) {
  const script = join(JOBWISE_DIR, SCRIPTS[mode]);
  const input = readStdin();
  for (const candidate of pythonCandidates()) {
    const result = runWith(candidate, script, input);
    if (result.error || result.status !== 0) {
      continue;
    }
    process.stderr.write(result.stderr);
    process.stdout.write(hookOutput(mode, result.stdout));
    return;
  }
  if (mode === "guard") {
    process.stdout.write(failClosed("could not run the browser safety guard (Python 3.10+ not found)") + "\n");
  } else {
    process.stderr.write(`Jobwise ${mode} hook skipped: Python 3.10+ not found\n`);
  }
}

export function main(mode = process.argv[2]) {
  if (!Object.hasOwn(SCRIPTS, mode)) {
    process.stderr.write("usage: node run-python.mjs guard|secrets|audit|session\n");
    process.stdout.write(mode === undefined ? "" : failClosed("unknown hook mode"));
    return 0;
  }
  try {
    runHook(mode);
  } catch (error) {
    process.stderr.write(`Jobwise hook runner error: ${error?.message ?? error}\n`);
    if (mode === "guard") {
      process.stdout.write(failClosed("the browser safety guard runner failed") + "\n");
    }
  }
  return 0;
}

function isEntryPoint() {
  try {
    return realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

if (isEntryPoint()) {
  process.exitCode = main();
}
