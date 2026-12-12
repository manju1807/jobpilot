// node --test integrations/browser/probe.test.mjs   (no network, no browser)
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { MCP_PACKAGE } from "./launch.mjs";
import { browsersDir, npmCacheDir, probe, splitSpec } from "./probe.mjs";

function fakeInstall({ withPackage = true, chromium = ["1259"] } = {}) {
  const root = mkdtempSync(join(tmpdir(), "jw-probe-"));
  const { name, version } = splitSpec(MCP_PACKAGE);
  const modules = join(root, "cache", "_npx", "abc123", "node_modules");
  if (withPackage) {
    mkdirSync(join(modules, ...name.split("/")), { recursive: true });
    writeFileSync(join(modules, ...name.split("/"), "package.json"),
      JSON.stringify({ version, dependencies: { playwright: "1.66.0" } }));
    mkdirSync(join(modules, "playwright-core"), { recursive: true });
    writeFileSync(join(modules, "playwright-core", "browsers.json"),
      JSON.stringify({ browsers: [{ name: "chromium", revision: "1259" }] }));
  }
  for (const rev of chromium) mkdirSync(join(root, "browsers", `chromium-${rev}`), { recursive: true });
  const env = { npm_config_cache: join(root, "cache"), PLAYWRIGHT_BROWSERS_PATH: join(root, "browsers") };
  return { root, env, modules };
}

test("splits a scoped package spec", () => {
  assert.deepEqual(splitSpec("@playwright/mcp@0.0.87"), { name: "@playwright/mcp", version: "0.0.87" });
});

test("finds the pinned package and the Chromium it needs", () => {
  const { root, env, modules } = fakeInstall();
  try {
    const found = probe(env, "linux");
    assert.equal(found.cached, modules);
    assert.equal(found.playwright, "1.66.0");
    assert.equal(found.chromium_wanted, "1259");
    assert.deepEqual(found.chromium_installed, ["1259"]);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test("reports a missing package and browser", () => {
  const { root, env } = fakeInstall({ withPackage: false, chromium: [] });
  try {
    const found = probe(env, "linux");
    assert.equal(found.cached, null);
    assert.equal(found.chromium_wanted, null);
    assert.deepEqual(found.chromium_installed, []);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test("default folders per platform", () => {
  assert.equal(npmCacheDir({ LOCALAPPDATA: "C:\\L" }, "win32"), join("C:\\L", "npm-cache"));
  assert.equal(browsersDir({ LOCALAPPDATA: "C:\\L" }, "win32"), join("C:\\L", "ms-playwright"));
  assert.ok(browsersDir({}, "darwin").endsWith(join("Library", "Caches", "ms-playwright")));
  assert.ok(browsersDir({ PLAYWRIGHT_BROWSERS_PATH: "0" }, "linux").endsWith(join(".cache", "ms-playwright")));
});
