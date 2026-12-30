import assert from "node:assert/strict";
import { test } from "node:test";
import { isNewer, readTestVersion } from "../src/testVersion.ts";

test("compares test versions by number", () => {
  assert.ok(isNewer("0.2.0-test.10", "0.2.0-test.9"));
  assert.ok(isNewer("0.3.0-test.1", "0.2.0-test.9"));
  assert.ok(!isNewer("0.2.0-test.9", "0.2.0-test.9"));
  assert.ok(!isNewer("0.2.0-test.9", "0.3.0-test.1"));
  assert.ok(!isNewer("0.3.0", "0.2.0-test.9"));
});

test("refuses an incomplete latest.json", () => {
  const good = { version: "0.2.0-test.5", sha256: "a".repeat(64), artifact: "https://example.com/LutrisUpdateChecker.zip" };
  assert.deepEqual(readTestVersion(good), good);
  for (const bad of [null, {}, { ...good, sha256: "" }, { ...good, version: "dev" }, { ...good, artifact: "file:///x" }]) {
    assert.throws(() => readTestVersion(bad));
  }
});
