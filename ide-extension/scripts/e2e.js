// Drives extension.js end to end against a running assistant, with a stand-in for the editor
// (fake-vscode.js): pair, link a folder, save, report errors, check a step, pause, unlink.
//
//   ASSISTANT_URL=http://127.0.0.1:8765 node scripts/e2e.js
//
// The assistant must be a throwaway one (it creates a workspace and a workshop).
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const Module = require("node:module");
const { make } = require("./fake-vscode");

const APP = process.env.ASSISTANT_URL || "http://127.0.0.1:8765";
process.env.ASSISTANT_URL = APP;
const H = { "X-Assistant-Request": "1", "Content-Type": "application/json" };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(method, route, body) {
  const response = await fetch(`${APP}/api/v1${route}`, { method, headers: H, body: body && JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(`${method} ${route}: ${response.status} ${JSON.stringify(data)}`);
  return data;
}

const SPOT = `package model;

public class ParkingSpot {
    private final SpotSize size;
    private Vehicle vehicle;

    public boolean canFit(Vehicle v) {
        return v.getSize() == size;
    }
}
`;

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "parking-lot-"));
  fs.mkdirSync(path.join(root, "model"));
  fs.writeFileSync(path.join(root, "model", "ParkingSpot.java"), SPOT);
  fs.writeFileSync(path.join(root, ".env"), "SECRET=1\n");
  fs.writeFileSync(path.join(root, ".gitignore"), "notes/\n");
  fs.mkdirSync(path.join(root, "notes"));
  fs.writeFileSync(path.join(root, "notes", "private.md"), "my notes\n");

  const workspace = await api("POST", "/workspaces", { title: "LLD", request_id: `e2e-w-${Date.now()}` });
  const workshop = await api("POST", `/workspaces/${workspace.id}/workshops`, {
    title: "Parking lot",
    request_id: `e2e-ws-${Date.now()}`,
    steps: [
      { title: "Spots", task: "A spot knows its size and whether a vehicle fits.", checks: ["Keeps its size", "canFit lets a smaller vehicle in"], files: [{ path: "model/ParkingSpot.java", purpose: "the spot" }, { path: "model/Vehicle.java" }] },
      { title: "Lot", task: "Floors of spots.", checks: ["Has floors"] },
    ],
  });
  const code = await api("POST", "/ide/devices", { name: "Fake editor" });

  const fake = make(root);
  const load = Module._load;
  Module._load = function (request, ...rest) {
    return request === "vscode" ? fake.vscode : load.call(this, request, ...rest);
  };
  const extension = require("../extension.js");
  extension.activate(fake.context);
  await sleep(200);
  assert.match(fake.statusItem.text, /not paired/);

  // Pair with the one-time code.
  fake.answers.input.push(code.code);
  await fake.vscode.commands.executeCommand("assistant.pair");
  assert.ok(await fake.context.secrets.get("assistant.ideKey"), "the key is kept in secret storage");
  assert.match(fake.statusItem.text, /not linked/);

  // Link the folder to the workshop (first in the picker) and confirm.
  fake.open("model/ParkingSpot.java", 8);
  fake.answers.quickPick.push((item) => item.target.kind === "workshop" && item.target.id === workshop.id);
  fake.answers.info.push("Link");
  await fake.vscode.commands.executeCommand("assistant.link");
  const link = fake.context.workspaceState.get("assistant.link");
  assert.ok(link && link.id, "linked");
  assert.match(fake.statusItem.text, /linked/);
  let files = (await api("GET", `/ide/links/${link.id}/files`)).files.map((f) => f.path);
  assert.deepEqual(files, [".gitignore", "model/ParkingSpot.java"], "not .env, nor what .gitignore lists");

  // He creates Vehicle.java and saves ParkingSpot.java with a change.
  fs.writeFileSync(path.join(root, "model", "Vehicle.java"), "package model;\n\npublic abstract class Vehicle {\n    abstract SpotSize getSize();\n}\n");
  fake.events.create.fire({ files: [] });
  const doc = fake.open("model/ParkingSpot.java", 8);
  doc.text = SPOT.replace("return v.getSize() == size;", "return v.getSize().ordinal() <= size.ordinal();");
  fake.events.save.fire(doc);
  // The editor reports an error on the file.
  fake.diagnostics.set(doc.uri.toString(), [new fake.vscode.Diagnostic(new fake.vscode.Range(3, 18, 3, 26), "SpotSize cannot be resolved to a type", 0)]);
  fake.events.diagnostics.fire({});
  await sleep(2_600);
  let state = await api("GET", `/ide/links/${link.id}/state`);
  assert.deepEqual(state.step.files.map((f) => [f.path, f.exists]), [["model/ParkingSpot.java", true], ["model/Vehicle.java", true]]);
  assert.deepEqual(state.link.problems.map((p) => [p.path, p.line, p.severity]), [["model/ParkingSpot.java", 4, "error"]]);
  const saved = await api("GET", `/ide/links/${link.id}/file?path=model/ParkingSpot.java`);
  assert.ok(saved.text.includes("ordinal() <= size.ordinal()"), "the saved text arrived");

  // Check the step: it becomes a workshop submission of the step's files.
  await fake.vscode.commands.executeCommand("assistant.checkStep");
  const shown = await api("GET", `/workshops/${workshop.id}`);
  const submission = shown.steps[0].submissions[0];
  assert.equal(submission.filename, "2 files");
  assert.ok(submission.content.startsWith("=== model/ParkingSpot.java ===\npackage model;"));
  assert.ok(submission.content.includes("=== model/Vehicle.java ==="));

  // Pause: nothing more is sent.
  await fake.vscode.commands.executeCommand("assistant.pause");
  assert.match(fake.statusItem.text, /paused/);
  doc.text = SPOT + "\n// after pausing\n";
  fake.events.save.fire(doc);
  await sleep(300);
  const afterPause = await api("GET", `/ide/links/${link.id}/file?path=model/ParkingSpot.java`);
  assert.ok(!afterPause.text.includes("after pausing"), "a paused link keeps nothing");

  // Unlink.
  await fake.vscode.commands.executeCommand("assistant.unlink");
  assert.match(fake.statusItem.text, /not linked/);
  state = await api("GET", `/ide/links/${link.id}`);
  assert.equal(state.state, "ended");

  extension.deactivate();
  console.log("e2e: pair, link, sync, problems, check, pause and unlink all worked");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
