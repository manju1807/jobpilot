// node --test hooks/run-python.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CANDIDATE_TIMEOUT_MS,
  PLUGIN_ROOT,
  childEnv,
  failClosed,
  guardOutput,
  pythonCandidates,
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
  assert.deepEqual(pythonCandidates({ JOBPILOT_PYTHON: " /opt/py " }, "linux"), [["/opt/py"]]);
  assert.deepEqual(pythonCandidates({}, "win32"), [["py", "-3"], ["python"], ["python3"]]);
  assert.deepEqual(pythonCandidates({}, "linux"), [["python3"], ["python"]]);
});
