"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const filter = require("../lib/filter");

test("the never-sent list is the same as the app's", () => {
  const python = fs.readFileSync(path.join(__dirname, "../../src/assistant/ide/files.py"), "utf8");
  const block = python.slice(python.indexOf("NEVER = ("), python.indexOf(")\n", python.indexOf("NEVER = (")));
  const listed = [...block.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(filter.NEVER, listed);
});

test("paths stay inside the folder", () => {
  assert.equal(filter.cleanPath("./model\\Vehicle.java"), "model/Vehicle.java");
  for (const bad of ["../x", "/etc/passwd", "~/x", "C:/x", "a/../../b", ""]) {
    assert.equal(filter.cleanPath(bad), null, bad);
  }
});

test("secrets, dependencies and build output are never sent", () => {
  for (const p of [".env", "src/.env.production", "keys/server.pem", "node_modules/a/b.js", "target/classes/A.class", ".git/config", "web/dist/app.js"]) {
    assert.ok(filter.excluded(p), p);
  }
  for (const p of ["src/main/java/Env.java", "model/ParkingSpot.java", "README.md"]) {
    assert.ok(!filter.excluded(p), p);
  }
  assert.ok(filter.excluded("notes/today.csv", ["*.csv"]));
});

test(".gitignore lines become plain patterns", () => {
  const patterns = filter.gitignorePatterns("# deps\n/coverage\nlogs/\n!keep.log\n**/tmp\n\n");
  assert.deepEqual(patterns, ["coverage", "logs/", "tmp"]);
  assert.ok(filter.excluded("coverage/index.html", patterns));
  assert.ok(filter.excluded("logs/today.txt", patterns));
});

test("only text under the size limit is sent", () => {
  assert.equal(filter.textOf(Buffer.from("class A {}")), "class A {}");
  assert.equal(filter.textOf(Buffer.from([0x89, 0x50, 0x00, 0x47])), null);
  assert.equal(filter.textOf(Buffer.from([0xc3, 0x28])), null);
  assert.equal(filter.textOf(Buffer.alloc(filter.MAX_FILE_BYTES + 1, 97)), null);
});
