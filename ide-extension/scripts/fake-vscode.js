// A small stand-in for the `vscode` module, enough to drive extension.js end to end against a
// running assistant (scripts/e2e.js). It records what the extension shows and lets the
// script answer prompts and fire editor events. It is not used by the extension itself.
"use strict";

const fs = require("node:fs");
const nodePath = require("node:path");

class EventEmitter {
  constructor() {
    this.listeners = [];
    this.event = (listener) => {
      this.listeners.push(listener);
      return { dispose: () => (this.listeners = this.listeners.filter((l) => l !== listener)) };
    };
  }
  fire(value) {
    for (const l of this.listeners) l(value);
  }
  dispose() {}
}

class Uri {
  constructor(fsPath) {
    this.fsPath = fsPath;
    this.scheme = "file";
    this.path = fsPath;
  }
  static file(p) {
    return new Uri(nodePath.resolve(p));
  }
  static joinPath(base, ...parts) {
    return new Uri(nodePath.join(base.fsPath, ...parts));
  }
  toString() {
    return `file://${this.fsPath}`;
  }
}

class Range {
  constructor(a, b, c, d) {
    this.start = { line: a, character: b };
    this.end = { line: c, character: d };
  }
}

class Diagnostic {
  constructor(range, message, severity) {
    Object.assign(this, { range, message, severity });
  }
}

class Document {
  constructor(uri, text) {
    this.uri = uri;
    this.text = text;
  }
  getText() {
    return this.text;
  }
}

function make(root) {
  const events = {
    save: new EventEmitter(), change: new EventEmitter(), active: new EventEmitter(),
    selection: new EventEmitter(), windowState: new EventEmitter(), diagnostics: new EventEmitter(),
    create: new EventEmitter(), del: new EventEmitter(), rename: new EventEmitter(), config: new EventEmitter(),
  };
  const shown = { info: [], warn: [], error: [], status: [] };
  const answers = { input: [], quickPick: [], info: [] };
  const commands = new Map();
  const diagnostics = new Map(); // uri string -> [Diagnostic]
  const notes = new Map();
  const folder = { uri: Uri.file(root), name: nodePath.basename(root), index: 0 };
  const statusItem = { text: "", tooltip: "", command: "", show() {}, dispose() {} };
  const settings = { "assistant.appUrl": process.env.ASSISTANT_URL, "assistant.idleSeconds": 5 };

  function walk(dir) {
    return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
      const full = nodePath.join(dir, e.name);
      return e.isDirectory() ? walk(full) : [Uri.file(full)];
    });
  }

  const vscode = {
    EventEmitter, Uri, Range, Diagnostic,
    RelativePattern: class { constructor(base, pattern) { Object.assign(this, { base, pattern }); } },
    CodeLens: class { constructor(range, command) { Object.assign(this, { range, command }); } },
    DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2, Hint: 3 },
    StatusBarAlignment: { Left: 1, Right: 2 },
    SymbolKind: { Class: 4, Method: 5, Enum: 9, Interface: 10, Function: 11, Struct: 22 },
    TextDocumentChangeReason: { Undo: 1, Redo: 2 },
    env: { appName: "Visual Studio Code (fake)" },
    extensions: { getExtension: () => undefined },
    workspace: {
      workspaceFolders: [folder],
      textDocuments: [],
      getConfiguration: (section) => ({ get: (key, fallback) => settings[`${section}.${key}`] ?? fallback }),
      findFiles: async (pattern) => walk(pattern.base.uri.fsPath),
      fs: { readFile: async (uri) => fs.readFileSync(uri.fsPath) },
      openTextDocument: async (uri) => new Document(uri, fs.readFileSync(uri.fsPath, "utf8")),
      onDidSaveTextDocument: events.save.event,
      onDidChangeTextDocument: events.change.event,
      onDidCreateFiles: events.create.event,
      onDidDeleteFiles: events.del.event,
      onDidRenameFiles: events.rename.event,
      onDidChangeConfiguration: events.config.event,
    },
    window: {
      activeTextEditor: undefined,
      state: { focused: true },
      createStatusBarItem: () => statusItem,
      showInputBox: async () => answers.input.shift(),
      showQuickPick: async (items) => {
        const pick = answers.quickPick.shift();
        const list = await items;
        return typeof pick === "function" ? list.find(pick) : list[pick ?? 0];
      },
      showInformationMessage: async (message, ...rest) => {
        shown.info.push(message);
        return answers.info.length ? answers.info.shift() : undefined;
      },
      showWarningMessage: async (message) => void shown.warn.push(message),
      showErrorMessage: async (message) => void shown.error.push(message),
      showWorkspaceFolderPick: async () => folder,
      setStatusBarMessage: (message) => void shown.status.push(message),
      registerWebviewViewProvider: () => ({ dispose() {} }),
      showTextDocument: async () => undefined,
      onDidChangeActiveTextEditor: events.active.event,
      onDidChangeTextEditorSelection: events.selection.event,
      onDidChangeWindowState: events.windowState.event,
    },
    languages: {
      createDiagnosticCollection: () => ({
        set: (uri, list) => notes.set(uri.toString(), list),
        clear: () => notes.clear(),
        dispose() {},
      }),
      registerCodeLensProvider: () => ({ dispose() {} }),
      onDidChangeDiagnostics: events.diagnostics.event,
      getDiagnostics: (uri) => (uri ? diagnostics.get(uri.toString()) || [] : [...diagnostics].map(([u, l]) => [new Uri(u.slice(7)), l])),
    },
    commands: {
      registerCommand: (name, fn) => {
        commands.set(name, fn);
        return { dispose() {} };
      },
      executeCommand: async (name, ...args) => (commands.has(name) ? commands.get(name)(...args) : undefined),
    },
  };

  const secrets = new Map();
  const state = new Map();
  const context = {
    secrets: { get: async (k) => secrets.get(k), store: async (k, v) => void secrets.set(k, v) },
    workspaceState: { get: (k) => state.get(k), update: async (k, v) => void state.set(k, v) },
    extensionUri: Uri.file(nodePath.join(__dirname, "..")),
  };

  /** Open a file in the fake editor, as if he clicked on it. */
  function open(rel, line = 1) {
    const uri = Uri.joinPath(folder.uri, ...rel.split("/"));
    const doc = new Document(uri, fs.readFileSync(uri.fsPath, "utf8"));
    vscode.workspace.textDocuments = [doc];
    vscode.window.activeTextEditor = { document: doc, selection: { active: { line: line - 1 }, isEmpty: true } };
    events.active.fire(vscode.window.activeTextEditor);
    return doc;
  }

  return { vscode, context, events, shown, answers, commands, diagnostics, notes, statusItem, folder, open, Document };
}

module.exports = { make };
