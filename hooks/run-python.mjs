#!/usr/bin/env node
// Runs a JobPilot Python hook with whichever Python 3 is installed.
//
// Why Node: hooks.json uses exec form ("command": "node", "args": [...]) so no shell is
// involved on any platform (Git Bash, sh and PowerShell all quote paths differently).
// These hooks only fire for jobpilot-browser tools, and that MCP server itself runs on
// Node, so Node is always present when the hooks matter.
//
// Usage: node run-python.mjs guard|audit   (hook JSON on stdin)
//
// Python is chosen from JOBPILOT_PYTHON, then `py -3`, `python`, `python3` on Windows,
// or `python3`, `python` elsewhere. A candidate that is missing (ENOENT), is the Windows
// Store stub (exit 9009) or exits non-zero is skipped; the hooks themselves always exit 0.
// If no Python works, the guard fails closed with an "ask" decision.

import { spawnSync } from "node:child_process";
import { readFileSync, realpathSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const SECURITY_DIR = join(dirname(fileURLToPath(import.meta.url)), "..", "scripts", "jobpilot", "security");
const SCRIPTS = { guard: "guard.py", audit: "audit_hook.py" };
const TIMEOUT_MS = 20000;

export function pythonCandidates(env = process.env, platform = process.platform) {
  if (env.JOBPILOT_PYTHON && env.JOBPILOT_PYTHON.trim()) {
    return [[env.JOBPILOT_PYTHON.trim()]];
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
      permissionDecisionReason: `JobPilot: ${reason}; asking to be safe`,
    },
  });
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
  return spawnSync(command, [...prefix, script], {
    input,
    stdio: ["pipe", "pipe", "pipe"],
    timeout: TIMEOUT_MS,
    windowsHide: true,
  });
}

function main() {
  const mode = process.argv[2];
  if (!Object.hasOwn(SCRIPTS, mode)) {
    process.stderr.write("usage: node run-python.mjs guard|audit\n");
    process.stdout.write(mode === undefined ? "" : failClosed("unknown hook mode"));
    return 0;
  }
  const script = join(SECURITY_DIR, SCRIPTS[mode]);
  const input = readStdin();
  for (const candidate of pythonCandidates()) {
    const result = runWith(candidate, script, input);
    if (result.error || result.status !== 0) {
      continue;
    }
    process.stdout.write(result.stdout);
    process.stderr.write(result.stderr);
    return 0;
  }
  if (mode === "guard") {
    process.stdout.write(failClosed("could not run the browser safety guard (Python 3.10+ not found)") + "\n");
  } else {
    process.stderr.write("JobPilot audit hook skipped: Python 3.10+ not found\n");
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
