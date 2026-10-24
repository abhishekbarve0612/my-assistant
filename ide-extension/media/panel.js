// The side panel. Plain DOM, no libraries; everything it knows comes from the extension
// host by message, and everything it does goes back the same way (it makes no requests).
"use strict";
(function () {
  const vscode = acquireVsCodeApi();
  const app = document.getElementById("app");
  let model = { paired: false, link: null, state: null, offline: false };
  let messages = [];
  let reply = null; // text of the reply streaming in, or null
  let activity = "";
  let error = "";

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "onclick") node.addEventListener("click", value);
      else if (key === "class") node.className = value;
      else node.setAttribute(key, value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(typeof child === "string" ? document.createTextNode(child) : child);
    }
    return node;
  }

  function button(label, command, kind) {
    return el("button", { class: kind || "", onclick: () => vscode.postMessage({ type: "command", command }) }, label);
  }

  function header() {
    if (!model.paired) {
      return el("section", { class: "card" },
        el("p", {}, "Pair this editor with your assistant to start. In the assistant, open Settings > Editors."),
        button("Pair with the assistant", "assistant.pair", "primary"));
    }
    if (!model.link) {
      return el("section", { class: "card" },
        el("p", {}, "Nothing in this window is being read."),
        el("p", { class: "muted" }, "Link a practice folder to a workshop, DSA session, interview or study chat. The assistant reads it and never changes it."),
        button("Link this folder", "assistant.link", "primary"));
    }
    const state = model.state && model.state.link.state;
    const where = model.offline ? "offline" : state === "paused" ? "paused" : "linked, read only";
    return el("section", { class: "bar" },
      el("span", { class: `dot ${model.offline ? "off" : state}` }),
      el("span", {}, `${model.link.label} · ${where}`),
      el("span", { class: "grow" }),
      state === "paused" ? button("Resume", "assistant.resume") : button("Pause", "assistant.pause"),
      button("Unlink", "assistant.unlink", "quiet"));
  }

  function step() {
    const s = model.state && model.state.step;
    if (!s) return null;
    return el("section", { class: "card" },
      el("div", { class: "eyebrow" }, `${s.workshop} · step ${s.ordinal} of ${s.total}`),
      el("h2", {}, s.title),
      el("p", {}, s.task),
      s.files.length ? el("ul", { class: "files" }, s.files.map((f) =>
        el("li", { class: f.exists ? "done" : "" }, el("span", { class: "tick" }, f.exists ? "✓" : "○"), " ",
          el("code", {}, f.path), f.purpose ? el("span", { class: "muted" }, ` ${f.purpose}`) : null))) : null,
      el("div", { class: "eyebrow" }, "Checks"),
      el("ol", { class: "checks" }, s.checks.map((c) => el("li", {}, c))),
      el("div", { class: "row" }, button("Check this step", "assistant.checkStep", "primary"),
        el("span", { class: "muted" }, `Hints used ${s.hints_used} of ${s.hints_total}`)));
  }

  function check() {
    const c = model.state && model.state.check;
    if (!c || !c.state) return null;
    if (c.state === "queued") return el("section", { class: "card" }, el("p", { class: "muted" }, "Checking your code…"));
    const loose = (model.state.notes || []).filter((n) => !n.path);
    const placed = (model.state.notes || []).filter((n) => n.path);
    return el("section", { class: "card" },
      el("div", { class: "eyebrow" }, `Last check · ${c.met} of ${c.of} met`),
      c.summary ? el("p", {}, c.summary) : null,
      el("ul", { class: "notes" }, [...placed, ...loose].map((n) =>
        el("li", { class: `note ${n.result}` },
          el("b", {}, { met: "Met", partly: "Partly", not_met: "Not met" }[n.result] || n.result), " ",
          el("span", {}, n.check), el("br"), el("span", { class: "muted" }, n.message), " ",
          n.path ? el("a", { href: "#", onclick: (e) => { e.preventDefault(); vscode.postMessage({ type: "open", path: n.path, line: n.line }); } }, `${n.path}:${n.line}`) : null))));
  }

  function nudge() {
    const st = model.state;
    if (!st) return null;
    if (st.offer) {
      return el("section", { class: "card offer" },
        el("p", {}, "You might be stuck. Want a nudge? It's a question to think about, not the answer."),
        el("div", { class: "row" },
          el("button", { class: "primary", onclick: () => vscode.postMessage({ type: "offer", take: true }) }, "Yes, nudge me"),
          el("button", { class: "quiet", onclick: () => vscode.postMessage({ type: "offer", take: false }) }, "Not now")));
    }
    if (st.nudge) {
      return el("section", { class: "card nudge" }, el("div", { class: "eyebrow" }, "Nudge"), el("p", {}, st.nudge.question));
    }
    return null;
  }

  function chat() {
    if (!model.link) return null;
    const items = messages.map((m) => el("div", { class: `msg ${m.role}` }, el("div", { class: "who" }, m.role === "user" ? "You" : "Assistant"), el("div", { class: "text" }, m.text)));
    if (reply !== null) {
      items.push(el("div", { class: "msg assistant streaming" }, el("div", { class: "who" }, "Assistant"), el("div", { class: "text" }, reply || activity || "…")));
    }
    const input = el("textarea", { rows: "3", placeholder: "Ask about your code, or say where you're stuck" });
    const send = () => {
      const text = input.value.trim();
      if (!text) return;
      input.value = "";
      vscode.postMessage({ type: "send", text });
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
    });
    return el("section", { class: "chat" },
      el("div", { class: "log" }, items),
      error ? el("p", { class: "error" }, error) : null,
      input,
      el("div", { class: "row" }, el("button", { class: "primary", onclick: send }, "Send"),
        button("Ask for a nudge", "assistant.nudge", "quiet")));
  }

  function render() {
    const focused = document.activeElement && document.activeElement.tagName === "TEXTAREA";
    const draft = focused ? document.activeElement.value : null;
    app.replaceChildren(header(), nudge(), step(), check(), chat());
    if (draft !== null) {
      const box = app.querySelector("textarea");
      box.value = draft;
      box.focus();
    }
    const log = app.querySelector(".log");
    if (log) log.scrollTop = log.scrollHeight;
  }

  window.addEventListener("message", (event) => {
    const m = event.data;
    if (m.type === "state") model = m;
    if (m.type === "messages") {
      messages = m.items;
      reply = null;
      activity = "";
    }
    if (m.type === "reply_start") reply = "";
    if (m.type === "reply_delta") reply = (reply || "") + m.text;
    if (m.type === "activity") activity = m.text;
    if (m.type === "error") error = m.text;
    else error = m.type === "messages" ? "" : error;
    render();
  });
  vscode.postMessage({ type: "ready" });
  render();
})();
