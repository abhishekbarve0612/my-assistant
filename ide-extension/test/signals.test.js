"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { Signals } = require("../lib/signals");

function clock() {
  let t = 1_000_000;
  return { now: () => t, advance: (ms) => (t += ms) };
}
const typed = (text, line = 3) => [{ startLine: line, removedChars: 0, removedLines: 0, insertedText: text }];
const erased = (chars, line = 3) => [{ startLine: line, removedChars: chars, removedLines: 0, insertedText: "" }];

test("idle counts only after some work, while a linked file is focused, once per stretch", () => {
  const c = clock();
  const s = new Signals({ stuckMinutes: 5, now: c.now });
  s.focus("A.java");
  c.advance(10 * 60_000);
  assert.deepEqual(s.minute().signals, []); // he opened it and is thinking: not stuck
  s.noteEdit("A.java", typed("int x;"));
  c.advance(4 * 60_000);
  assert.deepEqual(s.minute().signals, []);
  c.advance(60_000);
  const summary = s.minute();
  assert.deepEqual(summary.signals, ["idle"]);
  assert.equal(summary.idle_seconds, 300);
  c.advance(60_000);
  assert.deepEqual(s.minute().signals, []); // reported once until he makes progress again
  s.focus(null);
  s.noteEdit("A.java", typed("y = 2;"));
  c.advance(6 * 60_000);
  assert.deepEqual(s.minute().signals, []); // another app is in front
});

test("a space or a bracket is not progress", () => {
  const c = clock();
  const s = new Signals({ stuckMinutes: 2, now: c.now });
  s.focus("A.java");
  s.noteEdit("A.java", typed("return x;"));
  c.advance(60_000);
  s.noteEdit("A.java", typed(" "));
  c.advance(60_000);
  assert.deepEqual(s.minute().signals, ["idle"]);
});

test("the same error over three saves", () => {
  const s = new Signals();
  s.noteSave("A.java", ["cannot find symbol: size"]);
  s.noteSave("A.java", ["cannot find symbol: size", "missing return"]);
  assert.deepEqual(s.minute().signals, []);
  s.noteSave("A.java", ["cannot find symbol: size"]);
  assert.deepEqual(s.minute().signals, ["same_error"]);
  s.noteSave("A.java", ["other"]);
  assert.deepEqual(s.minute().signals, []);
});

test("rewriting the same lines again and again is churn; editing around is not", () => {
  const c = clock();
  const s = new Signals({ now: c.now });
  s.noteEdit("A.java", erased(30, 10));
  s.noteEdit("A.java", erased(30, 40));
  s.noteEdit("A.java", erased(30, 11));
  assert.deepEqual(s.minute().signals, []);
  s.noteEdit("A.java", erased(25, 12));
  assert.deepEqual(s.minute().signals, ["churn"]);
  c.advance(11 * 60_000);
  s.noteEdit("A.java", erased(25, 12));
  s.noteEdit("A.java", erased(25, 12));
  assert.deepEqual(s.minute().signals, []);
});

test("a long paste is counted, an undo is not, and nothing typed leaves the summary", () => {
  const s = new Signals();
  const big = Array.from({ length: 20 }, (_, i) => `line ${i}`).join("\n");
  s.noteEdit("A.java", typed(big));
  s.noteEdit("A.java", typed(big), { undo: true });
  const summary = s.minute();
  assert.deepEqual(summary.pastes, [{ path: "A.java", lines: 20 }]);
  assert.ok(!JSON.stringify(summary).includes("line 3"));
  assert.equal(summary.edits, 2);
  assert.deepEqual(s.minute().pastes, []);
});
