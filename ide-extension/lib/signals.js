// @ts-check
// Stuck signals, worked out on his Mac from editor events. Only counts and the signal names
// leave the machine (in the minute summary); never keystrokes or what was typed.
//
//   idle        the linked file is focused but nothing meaningful changed for N minutes,
//               after some work in this sitting (opening a file and thinking isn't stuck yet)
//   same_error  the same editor error is still there after three saves in a row
//   churn       the same few lines were deleted and written again twice or more in ten minutes
//
// The app decides whether any of this becomes an offer (src/assistant/ide/nudges.py).
"use strict";

const CHURN_WINDOW_MS = 10 * 60 * 1000;
const CHURN_BLOCK = 5; // lines per region
const CHURN_DELETES = 3; // the first writing, then two rewrites
const MEANINGFUL_CHARS = 3; // a change smaller than this (a space, a bracket) isn't progress
const PASTE_LINES = 15;

class Signals {
  /** @param {{ stuckMinutes?: number, now?: () => number }} [options] */
  constructor(options = {}) {
    this.stuckMs = (options.stuckMinutes || 5) * 60 * 1000;
    this.now = options.now || Date.now;
    this.lastProgress = null; // time of the last meaningful edit in this sitting
    this.idleReported = false;
    this.edits = 0;
    this.pastes = [];
    this.deletes = new Map(); // "path#block" -> [times]
    this.saves = new Map(); // path -> [error signature sets]
    this.pending = new Set();
    this.focusedPath = null;
  }

  setStuckMinutes(minutes) {
    if (Number.isFinite(minutes) && minutes > 0) this.stuckMs = minutes * 60 * 1000;
  }

  /** The window and editor focus: idle only counts while he's looking at a linked file. */
  focus(path) {
    this.focusedPath = path || null;
  }

  /**
   * One text change in a linked file.
   * @param {string} path
   * @param {{ startLine: number, removedChars: number, removedLines: number, insertedText: string }[]} changes
   * @param {{ undo?: boolean }} [how]
   */
  noteEdit(path, changes, how = {}) {
    const at = this.now();
    let size = 0;
    for (const change of changes) {
      size += change.removedChars + change.insertedText.length;
      const inserted = change.insertedText.split("\n").length - 1;
      if (!how.undo && inserted + 1 >= PASTE_LINES && change.removedChars === 0) {
        this.pastes.push({ path, lines: inserted + 1 });
      }
      if (change.removedChars >= 10 || change.removedLines >= 1) {
        const key = `${path}#${Math.floor(change.startLine / CHURN_BLOCK)}`;
        const times = (this.deletes.get(key) || []).filter((t) => at - t < CHURN_WINDOW_MS);
        times.push(at);
        this.deletes.set(key, times);
        if (times.length >= CHURN_DELETES) {
          this.pending.add("churn");
          this.deletes.set(key, []);
        }
      }
    }
    this.edits += changes.length;
    if (size >= MEANINGFUL_CHARS) {
      this.lastProgress = at;
      this.idleReported = false;
    }
  }

  /**
   * A save of a linked file, with the editor's errors for it at that moment.
   * @param {string} path
   * @param {string[]} errors
   */
  noteSave(path, errors) {
    const history = this.saves.get(path) || [];
    history.push(new Set(errors));
    while (history.length > 3) history.shift();
    this.saves.set(path, history);
    if (history.length === 3) {
      const [a, b, c] = history;
      if ([...a].some((e) => b.has(e) && c.has(e))) {
        this.pending.add("same_error");
        this.saves.set(path, []);
      }
    }
  }

  /** The minute's summary for the app; counters start again. */
  minute() {
    const at = this.now();
    if (
      this.focusedPath &&
      this.lastProgress !== null &&
      !this.idleReported &&
      at - this.lastProgress >= this.stuckMs
    ) {
      this.pending.add("idle");
      this.idleReported = true;
    }
    const summary = {
      signals: [...this.pending],
      edits: this.edits,
      idle_seconds: this.lastProgress === null ? 0 : Math.floor((at - this.lastProgress) / 1000),
      path: this.focusedPath,
      pastes: this.pastes.slice(0, 20),
    };
    this.pending.clear();
    this.edits = 0;
    this.pastes = [];
    return summary;
  }
}

module.exports = { Signals, PASTE_LINES };
