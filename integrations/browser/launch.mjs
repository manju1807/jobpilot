#!/usr/bin/env node
// Starts the jobpilot-browser MCP server (Playwright MCP) for Claude Code.
//
// .mcp.json runs: node "${CLAUDE_PLUGIN_ROOT}/integrations/browser/launch.mjs"
//
// 1. Resolve the state dir: JOBPILOT_STATE, else ~/.jobpilot.
// 2. If <state>/playwright.json is missing, write the default from
//    playwright.config.template.json (persistent Chromium profile, headed, no extension,
//    allowUnrestrictedFileAccess false).
//    `jobpilot.py browser config` writes the same file with extension args.
// 3. Spawn `npx -y @playwright/mcp@<pinned> --config <file>` with stdio inherited, forward
//    signals, and exit with the child's exit code.
//
// No dependencies. stdout belongs to the MCP protocol, so this file only writes to stderr.

import { spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, realpathSync, renameSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const MCP_PACKAGE = "@playwright/mcp@0.0.87";
export const CONFIG_FILENAME = "playwright.json";
export const PROFILE_DIRNAME = "browser-profile";
const OUTPUT_DIRNAME = "playwright-output";
const HERE = dirname(fileURLToPath(import.meta.url));
export const TEMPLATE_PATH = join(HERE, "playwright.config.template.json");
const FORWARDED_SIGNALS = ["SIGINT", "SIGTERM", "SIGHUP"];

export function stateDir(env = process.env, home = homedir()) {
  const raw = (env.JOBPILOT_STATE || "").trim();
  if (!raw) {
    return join(home, ".jobpilot");
  }
  const expanded = raw === "~" || raw.startsWith("~/") || raw.startsWith("~\\") ? join(home, raw.slice(1)) : raw;
  return resolve(expanded);
}

export function defaultConfig(template, state) {
  const config = structuredClone(template);
  const browser = { ...(config.browser || {}) };
  delete browser.isolated;
  browser.browserName = "chromium";
  browser.userDataDir = join(state, PROFILE_DIRNAME);
  const launch = { ...(browser.launchOptions || {}) };
  launch.channel = "chromium";
  launch.headless = false;
  launch.args = Array.isArray(launch.args) ? launch.args : [];
  browser.launchOptions = launch;
  config.browser = browser;
  // Keep Playwright MCP's default: no file:// navigation and no file access outside the
  // workspace roots. (`network.blockedOrigins` only takes http(s) origins, not file://.)
  config.allowUnrestrictedFileAccess = false;
  // Console logs and screenshots go to the state dir, not the user's project folder.
  config.outputDir = join(state, OUTPUT_DIRNAME);
  return config;
}

// cmd.exe (used for npx.cmd on Windows) searches the current folder before PATH unless
// NoDefaultCurrentDirectoryInExePath is set, so a planted npx.cmd in the project is ignored.
export function spawnEnv(env = process.env) {
  return { ...env, NoDefaultCurrentDirectoryInExePath: "1" };
}

export function ensureConfig(state, templatePath = TEMPLATE_PATH) {
  const file = join(state, CONFIG_FILENAME);
  if (existsSync(file)) {
    return { file, created: false };
  }
  const template = JSON.parse(readFileSync(templatePath, "utf8"));
  mkdirSync(state, { recursive: true });
  const tmp = `${file}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify(defaultConfig(template, state), null, 2) + "\n", "utf8");
  renameSync(tmp, file);
  return { file, created: true };
}

export function npxInvocation(configFile, platform = process.platform) {
  const args = ["-y", MCP_PACKAGE, "--config", configFile];
  if (platform !== "win32") {
    return { command: "npx", args, shell: false };
  }
  // npx is a .cmd shim on Windows; Node 20+ only spawns .cmd files through a shell.
  if (/["%^&|<>]/.test(configFile)) {
    throw new Error(`state dir path has characters cmd.exe cannot quote safely: ${configFile}`);
  }
  // One pre-quoted command string with no args: Node warns (DEP0190) when args go with shell:true.
  return { command: `npx.cmd -y ${MCP_PACKAGE} --config "${configFile}"`, args: [], shell: true };
}

function run() {
  const state = stateDir();
  const { file, created } = ensureConfig(state);
  if (created) {
    process.stderr.write(`jobpilot-browser: wrote default config ${file}\n`);
  }
  const { command, args, shell } = npxInvocation(file);
  const child = spawn(command, args, { stdio: "inherit", shell, windowsHide: true, env: spawnEnv() });
  const forward = (signal) => {
    if (!child.killed) {
      child.kill(signal);
    }
  };
  for (const signal of FORWARDED_SIGNALS) {
    process.on(signal, () => forward(signal));
  }
  child.on("error", (error) => {
    process.stderr.write(`jobpilot-browser: could not start npx (${error.message}). Install Node.js 18+ with npx.\n`);
    process.exit(1);
  });
  child.on("exit", (code, signal) => {
    process.exit(code ?? (signal ? 1 : 0));
  });
}

function isEntryPoint() {
  try {
    return realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

if (isEntryPoint()) {
  try {
    run();
  } catch (error) {
    process.stderr.write(`jobpilot-browser: ${error.message}\n`);
    process.exit(1);
  }
}
