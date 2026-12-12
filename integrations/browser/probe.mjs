// Read-only probe for `jobwise doctor`: is the jobwise-browser's Playwright installed?
//
//   node probe.mjs
//
// Prints one JSON object: the pinned @playwright/mcp spec, the npx cache folder that holds
// it (if any), the playwright version it depends on, the Chromium revision it expects, and
// the Chromium builds in the Playwright browsers folder. Runs under Node because the browser
// does: a Microsoft Store Python sees a virtualised AppData and would miss both folders.
// Downloads and installs nothing.

import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { MCP_PACKAGE } from "./launch.mjs";

export function splitSpec(spec) {
  const at = spec.lastIndexOf("@");
  return { name: spec.slice(0, at), version: spec.slice(at + 1) };
}

export function npmCacheDir(env = process.env, platform = process.platform) {
  if (env.npm_config_cache) return env.npm_config_cache;
  if (platform === "win32" && env.LOCALAPPDATA) return join(env.LOCALAPPDATA, "npm-cache");
  return join(homedir(), ".npm");
}

export function browsersDir(env = process.env, platform = process.platform) {
  const custom = env.PLAYWRIGHT_BROWSERS_PATH;
  if (custom && custom !== "0") return custom;
  if (platform === "win32" && env.LOCALAPPDATA) return join(env.LOCALAPPDATA, "ms-playwright");
  if (platform === "darwin") return join(homedir(), "Library", "Caches", "ms-playwright");
  return join(homedir(), ".cache", "ms-playwright");
}

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch {
    return {};
  }
}

function subdirs(dir) {
  try {
    return readdirSync(dir).filter((name) => statSync(join(dir, name)).isDirectory()).sort();
  } catch {
    return [];
  }
}

export function probe(env = process.env, platform = process.platform) {
  const { name, version } = splitSpec(MCP_PACKAGE);
  const npx = join(npmCacheDir(env, platform), "_npx");
  const modules = subdirs(npx)
    .map((entry) => join(npx, entry, "node_modules"))
    .find((dir) => readJson(join(dir, ...name.split("/"), "package.json")).version === version);
  const deps = modules ? readJson(join(modules, ...name.split("/"), "package.json")).dependencies || {} : {};
  const browsers = modules ? readJson(join(modules, "playwright-core", "browsers.json")).browsers || [] : [];
  const chromium = browsers.find((b) => b && b.name === "chromium");
  const dir = browsersDir(env, platform);
  return {
    package: MCP_PACKAGE,
    cached: modules || null,
    playwright: deps.playwright || deps["playwright-core"] || null,
    chromium_wanted: chromium ? String(chromium.revision) : null,
    browsers_dir: dir,
    browsers_dir_exists: existsSync(dir),
    chromium_installed: subdirs(dir).filter((d) => d.startsWith("chromium-")).map((d) => d.slice(9)),
  };
}

if (import.meta.url === pathToFileURL(process.argv[1] || "").href) {
  process.stdout.write(JSON.stringify(probe()) + "\n");
}
