// @ts-check
// Assistant IDE link for VS Code and Cursor (and other VS Code-based editors).
//
// Nothing is read until he links a folder. While a folder is linked, the extension sends the
// assistant on this Mac: the folder's file names, the text of files as they're saved (and of
// the file he's in after a short idle), the editor's errors and warnings for those files,
// and a small activity summary each minute (counts and stuck signals, never keystrokes).
// It shows the current step, notes from checks on his lines, nudges and a side-panel chat.
//
// It is read-only by construction: it never edits, creates, renames or deletes a file, and
// test/readonly.test.js fails the build if any API that could is used anywhere here.
"use strict";

const path = require("path");
const vscode = require("vscode");
const { Client, normaliseApp } = require("./lib/client");
const filter = require("./lib/filter");
const { Signals } = require("./lib/signals");

const KEY = "assistant.ideKey";
const LINK = "assistant.link";
const POLL_MS = 5_000;
const MINUTE_MS = 60_000;
const BATCH = 40;

/** @type {Bridge | undefined} */
let bridge;

function activate(context) {
  bridge = new Bridge(context);
  bridge.start();
}

function deactivate() {
  bridge?.dispose();
}

class Bridge {
  /** @param {vscode.ExtensionContext} context */
  constructor(context) {
    this.context = context;
    this.disposables = [];
    this.client = new Client({ app: this.appUrl() });
    this.link = context.workspaceState.get(LINK) || null; // { id, folder, label, kind }
    this.state = null;
    this.signals = new Signals();
    this.notes = vscode.languages.createDiagnosticCollection("assistant");
    this.status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
    this.dirty = new Map(); // path -> timer for the idle send of an unsaved file
    this.problemsTimer = null;
    this.offline = false;
    this.warnedAi = false;
    this.lensChanged = new vscode.EventEmitter();
    this.panel = new Panel(this);
  }

  appUrl() {
    return normaliseApp(vscode.workspace.getConfiguration("assistant").get("appUrl")) || "http://127.0.0.1:8000";
  }

  async start() {
    this.client.key = (await this.context.secrets.get(KEY)) || null;
    const c = (name, fn) => this.disposables.push(vscode.commands.registerCommand(name, fn));
    c("assistant.pair", () => this.pair());
    c("assistant.link", () => this.chooseLink());
    c("assistant.pause", () => this.changeState("pause"));
    c("assistant.resume", () => this.changeState("resume"));
    c("assistant.unlink", () => this.changeState("end"));
    c("assistant.checkStep", () => this.check({ scope: "step" }));
    c("assistant.checkFile", () => this.checkFile());
    c("assistant.checkClass", (args) => this.checkClass(args));
    c("assistant.askSelection", () => this.askSelection());
    c("assistant.nudge", () => this.askNudge());
    c("assistant.offer", () => this.answerOffer());
    c("assistant.openPanel", () => vscode.commands.executeCommand("assistant.panel.focus"));
    c("assistant.statusMenu", () => this.statusMenu());

    this.disposables.push(
      this.notes,
      this.status,
      vscode.window.registerWebviewViewProvider("assistant.panel", this.panel),
      vscode.languages.registerCodeLensProvider({ scheme: "file" }, new Lenses(this)),
      vscode.workspace.onDidSaveTextDocument((doc) => this.onSave(doc)),
      vscode.workspace.onDidChangeTextDocument((event) => this.onChange(event)),
      vscode.window.onDidChangeActiveTextEditor(() => this.onFocus()),
      vscode.window.onDidChangeTextEditorSelection(() => this.onFocus()),
      vscode.window.onDidChangeWindowState(() => this.onFocus()),
      vscode.languages.onDidChangeDiagnostics(() => this.onProblems()),
      vscode.workspace.onDidCreateFiles(() => this.sendTree()),
      vscode.workspace.onDidDeleteFiles((event) => this.onDelete(event.files)),
      vscode.workspace.onDidRenameFiles((event) => this.onRename(event.files)),
      vscode.workspace.onDidChangeConfiguration((event) => {
        if (event.affectsConfiguration("assistant.appUrl")) this.client.app = this.appUrl();
      }),
    );
    this.poller = setInterval(() => this.poll(), POLL_MS);
    this.minuter = setInterval(() => this.minute(), MINUTE_MS);
    this.render();
    if (this.link && this.folder()) {
      await this.poll();
      if (this.state && this.state.link.state === "linked") await this.fullSync();
    }
  }

  dispose() {
    clearInterval(this.poller);
    clearInterval(this.minuter);
    for (const timer of this.dirty.values()) clearTimeout(timer);
    for (const d of this.disposables) d.dispose();
  }

  // Pairing and linking

  async pair() {
    const code = await vscode.window.showInputBox({
      title: "Pair with your assistant",
      prompt: "In the assistant, open Settings > Editors and choose Pair an editor. Type the code it shows.",
      placeHolder: "ABCD-EFGH",
      ignoreFocusOut: true,
    });
    if (!code) return;
    try {
      const paired = await this.client.pair(code, vscode.env.appName);
      await this.context.secrets.store(KEY, paired.token);
      this.client.key = paired.token;
      vscode.window.showInformationMessage(`Paired as "${paired.name}". Now link a practice folder.`);
    } catch (error) {
      vscode.window.showErrorMessage(String(error.message || error));
    }
    this.render();
  }

  folder() {
    if (!this.link) return null;
    const folders = vscode.workspace.workspaceFolders || [];
    return folders.find((f) => f.uri.toString() === this.link.folder) || null;
  }

  async chooseLink() {
    if (!this.client.key) {
      const choice = await vscode.window.showWarningMessage("Pair this editor with the assistant first.", "Pair");
      if (choice) await this.pair();
      if (!this.client.key) return;
    }
    const folders = vscode.workspace.workspaceFolders || [];
    if (!folders.length) {
      vscode.window.showWarningMessage("Open your practice folder first, then link it.");
      return;
    }
    const folder = folders.length === 1 ? folders[0] : await vscode.window.showWorkspaceFolderPick({ placeHolder: "Which folder should the assistant read?" });
    if (!folder) return;
    let targets;
    try {
      targets = await this.client.targets();
    } catch (error) {
      vscode.window.showErrorMessage(String(error.message || error));
      return;
    }
    if (!targets.length) {
      vscode.window.showInformationMessage("Start a workshop, DSA session or interview in the assistant first, or open a study chat.");
      return;
    }
    const icons = { workshop: "$(tools)", dsa: "$(symbol-method)", interview: "$(person)", thread: "$(comment-discussion)" };
    const pick = await vscode.window.showQuickPick(
      targets.map((t) => ({ label: `${icons[t.kind] || ""} ${t.title}`, description: t.kind, target: t })),
      { placeHolder: `Link "${folder.name}" to…`, ignoreFocusOut: true },
    );
    if (!pick) return;
    const confirm = await vscode.window.showInformationMessage(
      `The assistant will read the files in "${folder.name}" (not .env, keys, build output or anything .gitignore lists) while it's linked. It never changes them.`,
      { modal: true },
      "Link",
    );
    if (confirm !== "Link") return;
    try {
      const made = await this.client.link({
        target_kind: pick.target.kind,
        target_id: pick.target.id,
        label: folder.name,
        excludes: await this.gitignore(folder),
      });
      this.link = { id: made.id, folder: folder.uri.toString(), label: folder.name, kind: pick.target.kind };
      await this.context.workspaceState.update(LINK, this.link);
      this.warnedAi = false;
      await this.poll();
      await this.fullSync();
      this.warnAboutAi();
      vscode.commands.executeCommand("assistant.panel.focus");
    } catch (error) {
      vscode.window.showErrorMessage(String(error.message || error));
    }
  }

  async gitignore(folder) {
    try {
      const bytes = await vscode.workspace.fs.readFile(vscode.Uri.joinPath(folder.uri, ".gitignore"));
      return filter.gitignorePatterns(Buffer.from(bytes).toString("utf8")).slice(0, 40);
    } catch {
      return [];
    }
  }

  warnAboutAi() {
    if (this.warnedAi || !vscode.workspace.getConfiguration("assistant").get("warnAboutAiCompletions", true)) return;
    const cursor = /cursor/i.test(vscode.env.appName);
    const copilot = !!vscode.extensions.getExtension("GitHub.copilot");
    const inline = vscode.workspace.getConfiguration("editor").get("inlineSuggest.enabled", true);
    if ((cursor || copilot) && inline) {
      this.warnedAi = true;
      vscode.window.showWarningMessage(
        `AI completions look switched on${cursor ? " (Cursor Tab)" : " (Copilot)"}. For practice, turn them off for this folder so the code is yours.`,
      );
    }
  }

  async changeState(action) {
    if (!this.link) return;
    try {
      await this.client.setState(this.link.id, action);
    } catch (error) {
      if (action !== "end") vscode.window.showErrorMessage(String(error.message || error));
    }
    if (action === "end") {
      this.link = null;
      this.state = null;
      this.notes.clear();
      await this.context.workspaceState.update(LINK, null);
    } else {
      await this.poll();
      if (action === "resume") await this.fullSync();
    }
    this.render();
  }

  // What is sent

  /** The path inside the linked folder, or null for files outside it or never sent. */
  relative(uri) {
    const folder = this.folder();
    if (!folder || uri.scheme !== "file") return null;
    const rel = path.relative(folder.uri.fsPath, uri.fsPath);
    if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) return null;
    const clean = filter.cleanPath(rel.split(path.sep).join("/"));
    if (!clean || filter.excluded(clean, this.excludes())) return null;
    return clean;
  }

  excludes() {
    return (this.state && this.state.watching && this.state.watching.excludes) || [];
  }

  linked() {
    return !!(this.link && this.state && this.state.link.state === "linked" && this.folder());
  }

  async fullSync() {
    const folder = this.folder();
    if (!this.linked() || !folder) return;
    const found = await vscode.workspace.findFiles(
      new vscode.RelativePattern(folder, "**/*"),
      "{**/node_modules/**,**/.git/**,**/build/**,**/dist/**,**/target/**,**/out/**,**/.venv/**,**/__pycache__/**}",
      2000,
    );
    const paths = [];
    for (const uri of found) {
      const rel = this.relative(uri);
      if (rel) paths.push({ uri, rel });
      if (paths.length >= filter.MAX_FILES) break;
    }
    const files = [];
    for (const { uri, rel } of paths) {
      const open = vscode.workspace.textDocuments.find((d) => d.uri.toString() === uri.toString());
      let text = open ? open.getText() : null;
      if (text === null) {
        try {
          text = filter.textOf(await vscode.workspace.fs.readFile(uri));
        } catch {
          text = null;
        }
      }
      if (text !== null && text.length <= filter.MAX_FILE_BYTES) files.push({ path: rel, text });
    }
    const tree = paths.map((p) => p.rel);
    for (let i = 0; i < Math.max(files.length, 1); i += BATCH) {
      await this.send({ files: files.slice(i, i + BATCH), tree: i === 0 ? tree : undefined, ...this.where() });
    }
    this.onProblems();
  }

  where() {
    const editor = vscode.window.activeTextEditor;
    if (!editor) return {};
    const rel = this.relative(editor.document.uri);
    return rel ? { active: { path: rel, line: editor.selection.active.line + 1 } } : {};
  }

  async send(body) {
    if (!this.linked()) return null;
    try {
      const result = await this.client.sync(this.link.id, body);
      this.setOffline(false);
      return result;
    } catch (error) {
      // Offline: nothing is queued up; the next save or the next link sends the file again.
      this.setOffline(error.code === "offline");
      return null;
    }
  }

  async sendTree() {
    if (this.linked()) await this.fullSync();
  }

  onSave(doc) {
    const rel = this.relative(doc.uri);
    if (!rel || !this.linked()) return;
    clearTimeout(this.dirty.get(rel));
    this.dirty.delete(rel);
    const errors = vscode.languages
      .getDiagnostics(doc.uri)
      .filter((d) => d.severity === vscode.DiagnosticSeverity.Error)
      .map((d) => d.message);
    this.signals.noteSave(rel, errors);
    this.send({ files: [{ path: rel, text: doc.getText() }], ...this.where() });
  }

  onChange(event) {
    const rel = this.relative(event.document.uri);
    if (!rel || !this.linked() || !event.contentChanges.length) return;
    this.signals.noteEdit(
      rel,
      event.contentChanges.map((c) => ({
        startLine: c.range.start.line,
        removedChars: c.rangeLength,
        removedLines: c.range.end.line - c.range.start.line,
        insertedText: c.text,
      })),
      { undo: event.reason === vscode.TextDocumentChangeReason.Undo || event.reason === vscode.TextDocumentChangeReason.Redo },
    );
    const idle = Math.max(5, Number(vscode.workspace.getConfiguration("assistant").get("idleSeconds", 20)));
    clearTimeout(this.dirty.get(rel));
    this.dirty.set(
      rel,
      setTimeout(() => {
        this.dirty.delete(rel);
        // The file he's in, unsaved, after a short pause in typing.
        if (vscode.window.activeTextEditor?.document === event.document) {
          this.send({ files: [{ path: rel, text: event.document.getText() }], ...this.where() });
        }
      }, idle * 1000),
    );
  }

  onFocus() {
    const editor = vscode.window.activeTextEditor;
    const rel = editor && vscode.window.state.focused ? this.relative(editor.document.uri) : null;
    this.signals.focus(rel);
  }

  onProblems() {
    if (!this.linked()) return;
    clearTimeout(this.problemsTimer);
    this.problemsTimer = setTimeout(() => {
      const problems = [];
      for (const [uri, list] of vscode.languages.getDiagnostics()) {
        const rel = this.relative(uri);
        if (!rel) continue;
        for (const d of list) {
          if (d.source === "assistant" || problems.length >= 100) continue;
          const severity = ["error", "warning", "info", "hint"][d.severity] || "info";
          if (severity === "error" || severity === "warning") {
            problems.push({ path: rel, line: d.range.start.line + 1, severity, message: d.message.slice(0, 500) });
          }
        }
      }
      this.send({ problems });
    }, 2_000);
  }

  onDelete(uris) {
    const removed = uris.map((u) => this.relative(u)).filter(Boolean);
    if (removed.length) this.send({ removed });
  }

  onRename(pairs) {
    const removed = pairs.map((p) => this.relative(p.oldUri)).filter(Boolean);
    if (removed.length) this.send({ removed });
    this.sendTree();
  }

  // Each minute: the activity summary, which may come back with an offer

  async minute() {
    if (!this.linked()) return;
    this.onFocus();
    const summary = this.signals.minute();
    if (!summary.signals.length && !summary.edits && !summary.pastes.length) return;
    if (!(this.state && this.state.watching && this.state.watching.pastes)) summary.pastes = [];
    try {
      const answer = await this.client.activity(this.link.id, summary);
      if (answer.offer && this.state) {
        this.state.offer = answer.offer;
        this.render();
      }
    } catch {
      /* offline: the signal is dropped, not queued */
    }
  }

  async poll() {
    if (!this.link || !this.client.key) return;
    try {
      const before = this.state;
      this.state = await this.client.state(this.link.id);
      this.setOffline(false);
      if (this.state.watching) this.signals.setStuckMinutes(this.state.watching.stuck_minutes);
      this.showNotes();
      if (before && this.state.nudge && (!before.nudge || before.nudge.at !== this.state.nudge.at)) {
        vscode.window.showInformationMessage(`Assistant: ${this.state.nudge.question}`, "Open the chat").then((open) => {
          if (open) vscode.commands.executeCommand("assistant.panel.focus");
        });
      }
    } catch (error) {
      if (error.status === 401 || error.status === 404) {
        this.state = null;
      }
      this.setOffline(error.code === "offline");
    }
    this.render();
  }

  setOffline(value) {
    if (this.offline !== value) {
      this.offline = value;
      this.render();
    }
  }

  // Checks, asks, nudges

  async check(body) {
    if (!this.linked()) {
      vscode.window.showWarningMessage("Link this folder to a session first.");
      return;
    }
    // Unsaved edits count too: open files are sent as they are in the editor, nothing is saved.
    await this.fullSync();
    try {
      const result = await this.client.check(this.link.id, body);
      if (result.turn) this.panel.follow(result.turn.turn_id);
      vscode.window.setStatusBarMessage("$(sync~spin) Assistant: checking…", 4_000);
      vscode.commands.executeCommand("assistant.panel.focus");
      await this.poll();
    } catch (error) {
      vscode.window.showErrorMessage(String(error.message || error));
    }
  }

  checkFile() {
    const editor = vscode.window.activeTextEditor;
    const rel = editor && this.relative(editor.document.uri);
    if (!rel) return vscode.window.showWarningMessage("Open a file in the linked folder first.");
    return this.check({ scope: "file", path: rel });
  }

  checkClass(args) {
    if (args && args.path) {
      return this.check({ scope: "class", path: args.path, symbol: args.symbol, start_line: args.start, end_line: args.end });
    }
    const editor = vscode.window.activeTextEditor;
    const rel = editor && this.relative(editor.document.uri);
    if (!rel) return vscode.window.showWarningMessage("Open a file in the linked folder first.");
    const sel = editor.selection;
    if (!sel.isEmpty) {
      return this.check({ scope: "class", path: rel, start_line: sel.start.line + 1, end_line: sel.end.line + 1 });
    }
    return this.check({ scope: "file", path: rel });
  }

  async askSelection() {
    const editor = vscode.window.activeTextEditor;
    if (!this.linked() || !editor) return;
    const rel = this.relative(editor.document.uri);
    const question = await vscode.window.showInputBox({ prompt: "What do you want to ask about this?", ignoreFocusOut: true });
    if (!question) return;
    await this.send(rel ? { files: [{ path: rel, text: editor.document.getText() }] } : {});
    const sel = editor.selection;
    try {
      const turn = await this.client.ask(this.link.id, {
        text: question,
        path: rel || undefined,
        start_line: rel ? sel.start.line + 1 : undefined,
        end_line: rel ? sel.end.line + 1 : undefined,
      });
      vscode.commands.executeCommand("assistant.panel.focus");
      this.panel.follow(turn.turn_id);
    } catch (error) {
      vscode.window.showErrorMessage(String(error.message || error));
    }
  }

  async askNudge() {
    if (!this.linked()) return;
    try {
      await this.client.askNudge(this.link.id);
      vscode.window.setStatusBarMessage("Assistant: thinking of a nudge…", 4_000);
    } catch (error) {
      vscode.window.showErrorMessage(String(error.message || error));
    }
  }

  async answerOffer(take) {
    const offer = this.state && this.state.offer;
    if (!offer) return;
    if (take === undefined) {
      const choice = await vscode.window.showInformationMessage("Looks like you might be stuck. Want a nudge?", "Yes, nudge me", "Not now");
      take = choice === "Yes, nudge me";
      if (!choice) return;
    }
    try {
      await this.client.answerOffer(this.link.id, offer.id, take);
    } catch {
      /* passed */
    }
    this.state.offer = null;
    this.render();
  }

  statusMenu() {
    const items = [];
    if (!this.client.key) items.push({ label: "Pair with the assistant", command: "assistant.pair" });
    else if (!this.link) items.push({ label: "Link this folder", command: "assistant.link" });
    else {
      items.push({ label: "$(comment-discussion) Open the side panel", command: "assistant.openPanel" });
      items.push({ label: "$(checklist) Check this step", command: "assistant.checkStep" });
      if (this.state && this.state.link.state === "paused") items.push({ label: "$(play) Resume reading", command: "assistant.resume" });
      else items.push({ label: "$(debug-pause) Pause reading", command: "assistant.pause" });
      items.push({ label: "$(close) Unlink this folder", command: "assistant.unlink" });
    }
    vscode.window.showQuickPick(items).then((pick) => pick && vscode.commands.executeCommand(pick.command));
  }

  // Showing things

  showNotes() {
    this.notes.clear();
    const folder = this.folder();
    if (!folder || !this.state) return;
    const byFile = new Map();
    for (const note of this.state.notes || []) {
      if (!note.path || !note.line) continue;
      const range = new vscode.Range(note.line - 1, 0, (note.end_line || note.line) - 1, 1000);
      const mark = { met: "✓ met", partly: "◐ partly", not_met: "✗ not met" }[note.result] || note.result;
      const d = new vscode.Diagnostic(range, `${mark}: ${note.check}. ${note.message}`, note.result === "met" ? vscode.DiagnosticSeverity.Hint : vscode.DiagnosticSeverity.Information);
      d.source = "assistant";
      const uri = vscode.Uri.joinPath(folder.uri, ...note.path.split("/"));
      byFile.set(uri.toString(), [...(byFile.get(uri.toString()) || []), [uri, d]]);
    }
    for (const entries of byFile.values()) this.notes.set(entries[0][0], entries.map((e) => e[1]));
  }

  render() {
    const s = this.status;
    if (!this.client.key) {
      s.text = "$(plug) Assistant: not paired";
      s.tooltip = "Pair this editor with the assistant on this Mac";
    } else if (!this.link) {
      s.text = "$(eye-closed) Assistant: not linked";
      s.tooltip = "Nothing in this window is being read. Click to link a practice folder.";
    } else if (this.offline) {
      s.text = "$(debug-disconnect) Assistant: offline";
      s.tooltip = "The assistant isn't running. Nothing is being sent.";
    } else if (this.state && this.state.offer) {
      s.text = "$(lightbulb) Want a nudge?";
      s.tooltip = "You might be stuck. Click for a question to think about (not the answer).";
      s.command = "assistant.offer";
      s.show();
      this.panel.update();
      return;
    } else if (this.state && this.state.link.state === "paused") {
      s.text = "$(debug-pause) Assistant: paused";
      s.tooltip = `"${this.link.label}" is linked but nothing is being read.`;
    } else {
      s.text = "$(eye) Assistant: linked";
      s.tooltip = `Reading "${this.link.label}" (read only). Click for options.`;
    }
    s.command = "assistant.statusMenu";
    s.show();
    this.panel.update();
  }
}

/** "Check this class" above classes and functions in the linked folder. */
class Lenses {
  constructor(bridge) {
    this.bridge = bridge;
    this.onDidChangeCodeLenses = bridge.lensChanged.event;
  }

  async provideCodeLenses(document) {
    const rel = this.bridge.linked() ? this.bridge.relative(document.uri) : null;
    if (!rel) return [];
    let symbols;
    try {
      symbols = await vscode.commands.executeCommand("vscode.executeDocumentSymbolProvider", document.uri);
    } catch {
      return [];
    }
    const wanted = new Set([vscode.SymbolKind.Class, vscode.SymbolKind.Interface, vscode.SymbolKind.Enum, vscode.SymbolKind.Struct, vscode.SymbolKind.Function]);
    const lenses = [];
    const walk = (list, depth) => {
      for (const sym of list || []) {
        if (!sym.range) continue;
        if (wanted.has(sym.kind) || (depth > 0 && sym.kind === vscode.SymbolKind.Method && depth < 2)) {
          if (wanted.has(sym.kind)) {
            lenses.push(
              new vscode.CodeLens(sym.range, {
                title: `$(checklist) Ask the assistant to check ${sym.name}`,
                command: "assistant.checkClass",
                arguments: [{ path: rel, symbol: sym.name, start: sym.range.start.line + 1, end: sym.range.end.line + 1 }],
              }),
            );
          }
        }
        if (depth < 1) walk(sym.children, depth + 1);
      }
    };
    walk(symbols, 0);
    return lenses;
  }
}

/** The side panel: the step, notes that aren't on a line, the nudge, and the chat. */
class Panel {
  constructor(bridge) {
    this.bridge = bridge;
    this.view = null;
  }

  resolveWebviewView(view) {
    this.view = view;
    const media = vscode.Uri.joinPath(this.bridge.context.extensionUri, "media");
    view.webview.options = { enableScripts: true, localResourceRoots: [media] };
    const nonce = Math.random().toString(36).slice(2) + Date.now().toString(36);
    const script = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "panel.js"));
    const style = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "panel.css"));
    view.webview.html = `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${view.webview.cspSource}; script-src 'nonce-${nonce}';">
<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="${style}"></head>
<body><main id="app"></main><script nonce="${nonce}" src="${script}"></script></body></html>`;
    view.webview.onDidReceiveMessage((message) => this.receive(message));
    view.onDidChangeVisibility(() => view.visible && this.loadMessages());
    this.update();
    this.loadMessages();
  }

  post(message) {
    this.view?.webview.postMessage(message);
  }

  update() {
    const b = this.bridge;
    this.post({
      type: "state",
      paired: !!b.client.key,
      link: b.link,
      offline: b.offline,
      state: b.state,
    });
  }

  async loadMessages() {
    const b = this.bridge;
    if (!b.link || !b.client.key) return;
    try {
      const messages = await b.client.messages(b.link.id);
      this.post({ type: "messages", items: messages.items.slice(-40) });
      if (messages.running_turn) this.follow(messages.running_turn.turn_id);
    } catch {
      /* offline */
    }
  }

  async follow(turnId) {
    const b = this.bridge;
    if (!b.link || this.following === turnId) return;
    this.following = turnId;
    this.post({ type: "reply_start" });
    try {
      await b.client.follow(b.link.id, turnId, (event) => {
        if (event.type === "text_delta") this.post({ type: "reply_delta", text: event.payload.text });
        if (event.type === "tool_activity") this.post({ type: "activity", text: event.payload.summary || "" });
      });
    } catch {
      /* the reply is still saved; it shows on the next load */
    }
    this.following = null;
    await this.loadMessages();
    await b.poll();
  }

  async receive(message) {
    const b = this.bridge;
    switch (message.type) {
      case "ready":
        this.update();
        return this.loadMessages();
      case "send": {
        if (!b.linked()) return;
        try {
          const turn = await b.client.ask(b.link.id, { text: String(message.text || "").slice(0, 4000) });
          await this.loadMessages();
          return this.follow(turn.turn_id);
        } catch (error) {
          return this.post({ type: "error", text: String(error.message || error) });
        }
      }
      case "command":
        if (/^assistant\.[a-zA-Z]+$/.test(message.command)) return vscode.commands.executeCommand(message.command);
        return undefined;
      case "offer":
        return b.answerOffer(!!message.take);
      case "open": {
        const folder = b.folder();
        const rel = filter.cleanPath(message.path);
        if (!folder || !rel) return undefined;
        const uri = vscode.Uri.joinPath(folder.uri, ...rel.split("/"));
        const doc = await vscode.workspace.openTextDocument(uri);
        const line = Math.max(0, (message.line || 1) - 1);
        return vscode.window.showTextDocument(doc, { selection: new vscode.Range(line, 0, line, 0) });
      }
      default:
        return undefined;
    }
  }
}

module.exports = { activate, deactivate };
