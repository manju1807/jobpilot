// node --test hooks/run-python.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CANDIDATE_TIMEOUT_MS,
  PLUGIN_ROOT,
  childEnv,
  failClosed,
  guardOutput,
  hookOutput,
  pythonCandidates,
  secretsOutput,
  spawnOptions,
} from "./run-python.mjs";

const decision = (text) => JSON.parse(text).hookSpecificOutput?.permissionDecision;

test("guard output passes through only a JSON object", () => {
  assert.equal(guardOutput("{}\n"), "{}");
  const ask = failClosed("x");
  assert.equal(guardOutput(ask), ask);
});

test("empty, garbled or non-object guard output asks", () => {
  for (const stdout of ["", "   ", "allow", "[]", "null", "42", '"ok"', "{", Buffer.from("")]) {
    assert.equal(decision(guardOutput(stdout)), "ask", JSON.stringify(String(stdout)));
  }
});

test("children run from the plugin root with a short timeout", () => {
  const options = spawnOptions(Buffer.from("{}"), { PATH: "x" });
  assert.equal(options.cwd, PLUGIN_ROOT);
  assert.equal(options.timeout, CANDIDATE_TIMEOUT_MS);
  assert.equal(CANDIDATE_TIMEOUT_MS, 8000);
  assert.equal(options.env.NoDefaultCurrentDirectoryInExePath, "1");
  assert.equal(options.env.PATH, "x");
});

test("child env keeps the caller's variables", () => {
  assert.deepEqual(childEnv({ A: "1" }), { A: "1", NoDefaultCurrentDirectoryInExePath: "1" });
});

test("python candidates", () => {
  assert.deepEqual(pythonCandidates({ JOBWISE_PYTHON: " /opt/py " }, "linux"), [["/opt/py"]]);
  assert.deepEqual(pythonCandidates({}, "win32"), [["py", "-3"], ["python"], ["python3"]]);
  assert.deepEqual(pythonCandidates({}, "linux"), [["python3"], ["python"]]);
});

test("session mode maps to the hooks package", async () => {
  const source = (await import("node:fs")).readFileSync(new URL("./run-python.mjs", import.meta.url), "utf8");
  assert.match(source, /session: join\("hooks", "session_note\.py"\)/);
});

test("prompt mode maps to the hooks package", async () => {
  const source = (await import("node:fs")).readFileSync(new URL("./run-python.mjs", import.meta.url), "utf8");
  assert.match(source, /prompt: join\("hooks", "approval_prompt\.py"\)/);
});

const DENY = JSON.stringify({
  hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: "x" },
});

test("secrets output passes a deny object through", () => {
  assert.equal(secretsOutput(DENY + "\n"), DENY + "\n");
  assert.equal(decision(secretsOutput(DENY)), "deny");
});

test("empty, garbled or non-object secrets output prints nothing (never blocks)", () => {
  for (const stdout of ["", "  ", "allow", "[]", "null", "42", '"ok"', "{", Buffer.from(""), undefined]) {
    assert.equal(secretsOutput(stdout), "", JSON.stringify(String(stdout)));
  }
});

test("hook output per mode: guard asks on garbage, secrets stays silent", () => {
  assert.equal(decision(hookOutput("guard", "")), "ask");
  assert.equal(hookOutput("secrets", ""), "");
  assert.equal(hookOutput("secrets", "garbage"), "");
  assert.equal(hookOutput("audit", "anything"), "anything");
});

test("secrets mode maps to the security package", async () => {
  const source = (await import("node:fs")).readFileSync(new URL("./run-python.mjs", import.meta.url), "utf8");
  assert.match(source, /secrets: join\("security", "secrets_guard\.py"\)/);
});

test("secrets mode with no working Python prints nothing", async () => {
  const { spawnSync } = await import("node:child_process");
  const { fileURLToPath } = await import("node:url");
  const runner = fileURLToPath(new URL("./run-python.mjs", import.meta.url));
  const payload = JSON.stringify({ tool_name: "Read", tool_input: { file_path: "README.md" } });
  const result = spawnSync(process.execPath, [runner, "secrets"], {
    input: payload,
    env: { ...process.env, JOBWISE_PYTHON: "jobwise-no-such-python" },
    encoding: "utf8",
  });
  assert.equal(result.status, 0);
  assert.equal(result.stdout, "");
});
