"use strict";
// The extension must never change his files. These are the editor and Node APIs that could
// write, create, rename or delete a file, or edit a document; none may appear in its code.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const FORBIDDEN = [
  /WorkspaceEdit/, /applyEdit/, /\.edit\(/, /insertSnippet/, /TextEdit\b/, /\bsaveAll\b/, /\.save\(/,
  /fs\.writeFile/, /fs\.delete/, /fs\.rename/, /fs\.copy/, /fs\.createDirectory/,
  /require\(["']fs["']\)/, /require\(["']node:fs["']\)/, /require\(["']child_process["']\)/,
  /\.update\(["'][^"']+["'],[^)]*ConfigurationTarget/, /createTerminal/, /sendText/,
];

function sources(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return ["test", "scripts", "node_modules"].includes(entry.name) ? [] : sources(full);
    return entry.name.endsWith(".js") ? [full] : [];
  });
}

test("no code in the extension can change a file", () => {
  const root = path.join(__dirname, "..");
  const found = [];
  for (const file of sources(root)) {
    const text = fs.readFileSync(file, "utf8");
    for (const pattern of FORBIDDEN) {
      if (pattern.test(text)) found.push(`${path.relative(root, file)}: ${pattern}`);
    }
  }
  assert.deepEqual(found, []);
});

test("every command in the manifest is registered, and only those", () => {
  const root = path.join(__dirname, "..");
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
  const listed = manifest.contributes.commands.map((c) => c.command).sort();
  const code = fs.readFileSync(path.join(root, "extension.js"), "utf8");
  const registered = [...code.matchAll(/c\("(assistant\.[a-zA-Z]+)"/g)].map((m) => m[1]);
  const internal = ["assistant.offer", "assistant.statusMenu"];
  assert.deepEqual(registered.filter((c) => !internal.includes(c)).sort(), listed);
});
