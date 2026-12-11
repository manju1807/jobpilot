// node --test integrations/browser/launch.test.mjs   (no network, no browser)
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import {
  MCP_PACKAGE,
  TEMPLATE_PATH,
  defaultConfig,
  ensureConfig,
  npxInvocation,
  spawnEnv,
  stateDir,
} from "./launch.mjs";
import { failClosed, pythonCandidates } from "../../hooks/run-python.mjs";

test("pins Playwright MCP 0.0.87", () => {
  assert.equal(MCP_PACKAGE, "@playwright/mcp@0.0.87");
});

test("state dir comes from JOBPILOT_STATE, else ~/.jobpilot", () => {
  const home = join(tmpdir(), "fictional-home");
  assert.equal(stateDir({}, home), join(home, ".jobpilot"));
  assert.equal(stateDir({ JOBPILOT_STATE: "  " }, home), join(home, ".jobpilot"));
  const custom = join(tmpdir(), "jp-state");
  assert.equal(stateDir({ JOBPILOT_STATE: custom }, home), custom);
  assert.equal(stateDir({ JOBPILOT_STATE: "~/jp" }, home), join(home, "jp"));
});

test("default config: persistent headed Chromium, no isolated, no extension", () => {
  const template = JSON.parse(readFileSync(TEMPLATE_PATH, "utf8"));
  const config = defaultConfig({ ...template, browser: { ...template.browser, isolated: true } }, "/state");
  assert.equal(config.browser.browserName, "chromium");
  assert.equal(config.browser.userDataDir, join("/state", "browser-profile"));
  assert.equal(config.browser.launchOptions.channel, "chromium");
  assert.equal(config.browser.launchOptions.headless, false);
  assert.deepEqual(config.browser.launchOptions.args, []);
  assert.ok(!("isolated" in config.browser));
  assert.equal(config.allowUnrestrictedFileAccess, false);
  assert.equal(config.outputDir, join("/state", "playwright-output"));
});

test("template and default config never allow unrestricted file access", () => {
  const template = JSON.parse(readFileSync(TEMPLATE_PATH, "utf8"));
  assert.equal(template.allowUnrestrictedFileAccess, false);
  const config = defaultConfig({ ...template, allowUnrestrictedFileAccess: true }, "/state");
  assert.equal(config.allowUnrestrictedFileAccess, false);
  assert.ok(!("allowedOrigins" in (config.network || {})), "no allow-list");
});

test("npx is spawned without searching the current folder", () => {
  assert.equal(spawnEnv({ PATH: "p" }).NoDefaultCurrentDirectoryInExePath, "1");
  assert.equal(spawnEnv({ PATH: "p" }).PATH, "p");
});

test("ensureConfig writes the default once and keeps an existing file", () => {
  const state = mkdtempSync(join(tmpdir(), "jp-launch-"));
  const first = ensureConfig(state);
  assert.equal(first.created, true);
  const written = JSON.parse(readFileSync(first.file, "utf8"));
  assert.equal(written.browser.userDataDir, join(state, "browser-profile"));
  writeFileSync(first.file, '{"browser":{"browserName":"chromium","custom":1}}');
  const second = ensureConfig(state);
  assert.equal(second.created, false);
  assert.equal(JSON.parse(readFileSync(second.file, "utf8")).browser.custom, 1);
  rmSync(state, { recursive: true, force: true });
});

test("npx invocation per platform", () => {
  const posix = npxInvocation("/s/playwright.json", "linux");
  assert.deepEqual(posix, { command: "npx", args: ["-y", MCP_PACKAGE, "--config", "/s/playwright.json"], shell: false });
  const win = npxInvocation("C:\\Users\\A B\\.jobpilot\\playwright.json", "win32");
  assert.equal(win.command, `npx.cmd -y ${MCP_PACKAGE} --config "C:\\Users\\A B\\.jobpilot\\playwright.json"`);
  assert.equal(win.shell, true);
  assert.deepEqual(win.args, []);
  assert.throws(() => npxInvocation('C:\\bad"path\\playwright.json', "win32"));
});

test("hook runner picks a Python and fails closed", () => {
  assert.deepEqual(pythonCandidates({}, "linux"), [["python3"], ["python"]]);
  assert.deepEqual(pythonCandidates({}, "win32"), [["py", "-3"], ["python"], ["python3"]]);
  assert.deepEqual(pythonCandidates({ JOBPILOT_PYTHON: "/opt/py" }, "linux"), [["/opt/py"]]);
  const output = JSON.parse(failClosed("no python"));
  assert.equal(output.hookSpecificOutput.permissionDecision, "ask");
  assert.match(output.hookSpecificOutput.permissionDecisionReason, /^JobPilot: /);
});
