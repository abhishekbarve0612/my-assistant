import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { listEditors, pairEditor, unpairEditor, type EditorDevice, type EditorPair } from "../../api/editors";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";

import { EditorPreferenceForm } from "./EditorPreferenceForm";

const message = (e: unknown) => e instanceof ApiError ? e.code === "route_missing" ? "The running assistant does not provide editor pairing yet. Restart the assistant backend from this project, then check paired editors." : e.message : "Couldn't reach editor settings. Your input is kept.";
const uncertain = (e: unknown) => !(e instanceof ApiError) || e.code === "offline" || e.status >= 500;

export function EditorsSettings() {
  const [preferencesOpened, setPreferencesOpened] = useState(false);
  return <>
    <EditorConnections />
    <details className="owner-settings-disclosure" onToggle={event => { if (event.currentTarget.open) setPreferencesOpened(true); }}>
      <summary>Editor sharing preferences</summary>
      {preferencesOpened && <EditorPreferenceForm />}
    </details>
  </>;
}

interface Pending { kind: "pair" | "revoke"; id: string | null; at: number }
const isPending = (v: unknown): v is Pending | null => v === null || !!v && typeof v === "object" && "kind" in v && ["pair", "revoke"].includes(String(v.kind)) && "id" in v && (v.id === null || typeof v.id === "string") && "at" in v && typeof v.at === "number";

function EditorConnections() {
  const [devices, setDevices] = useState<EditorDevice[] | null>(null); const [name, setName] = useState("My editor");
  const [code, setCode] = useState<EditorPair | null>(null); const [now, setNow] = useState(Date.now());
  const [error, setError] = useState<string | null>(null); const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true); const [confirm, setConfirm] = useState<EditorDevice | null>(null);
  const pending = useStoredDraft<Pending | null>("editors:pending-device", null, isPending);
  const reader = useRef<AbortController | null>(null); const writer = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setLoading(true); setError(null);
    try { const found = await listEditors(controller.signal); if (controller.signal.aborted) return false; setDevices(found); return found; }
    catch (e) { if (!controller.signal.aborted) setError(message(e)); return false; }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  useEffect(() => { if (!code) return; const timer = window.setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, [code]);
  const run = async (action: "pair" | "revoke", device?: EditorDevice) => {
    if (writer.current || busy || loading || pending.value) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus("");
    pending.setValue({ kind: action, id: device?.id ?? null, at: Date.now() });
    try {
      if (action === "pair") { const result = await pairEditor(name.trim(), controller.signal); if (!controller.signal.aborted) { setCode(result); setNow(Date.now()); setStatus("Pairing code created. It is shown only on this screen."); } }
      else { await unpairEditor(device!.id, controller.signal); if (!controller.signal.aborted) { setDevices((old) => old?.filter((d) => d.id !== device!.id) ?? null); setConfirm(null); setStatus(`Unpaired ${device!.name}. Its linked folders are paused.`); } }
      if (!controller.signal.aborted) pending.clear();
    } catch (e) { if (!controller.signal.aborted) { if (!uncertain(e)) pending.clear(); setConfirm(null); setError(uncertain(e) ? "Couldn't confirm the editor change. Check paired editors before another action. No request was repeated." : message(e)); } }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const check = async () => {
    const found = await load();
    if (found && pending.value?.kind === "revoke" && !found.some((d) => d.id === pending.value?.id)) { pending.clear(); setStatus("The editor is no longer paired."); }
    if (found && code && found.some((d) => d.id === code.id)) { setCode(null); setStatus("Editor paired. Choose Link this folder in your editor when you are ready to share a practice folder."); }
  };
  const expired = code !== null && Date.parse(code.expires_at) <= now;
  return <section className="settings-section" aria-label="Editor connections">
    <h3>Pair an editor</h3><p className="section-intro">Pair VS Code or Cursor to share a selected practice folder, read only. The assistant cannot edit your files or run terminal commands. Zed and IntelliJ can use a watched folder from a learning session.</p>
    <p>Generate a pairing code below. Then open your editor’s Command Palette, run <strong>Assistant: Pair with the assistant</strong>, and enter the code. The Assistant IDE Link extension must be installed in VS Code or Cursor.</p>
    <Notice notice={error ? { message: error, action: { label: "Check paired editors", run: () => void check() } } : null} />
    {loading && devices === null && <Loading label="Loading paired editors…" />}
    {devices?.length === 0 && <p className="muted">No paired editors.</p>}

    <form className="settings-form" noValidate onSubmit={(e) => { e.preventDefault(); void run("pair"); }}>
      <Field label="Editor name"><input maxLength={100} value={name} disabled={busy || !!pending.value} onChange={(e) => setName(e.target.value)} /></Field>
      <div className="form-actions"><Button type="submit" variant="outline" busy={busy} disabled={!devices || !name.trim() || busy || loading || !!pending.value || !!code && !expired}>Generate pairing code</Button><Button disabled={busy || loading} onClick={() => void check()}>Refresh paired editors</Button></div>
    </form>
    <ul className="folder-list">{devices?.map((d) => <li key={d.id}><div><strong>{d.name}</strong><small>{d.editor || "Editor"} · Last used: {d.last_used_at ? new Date(d.last_used_at).toLocaleString() : "Not yet used"}</small></div><Button disabled={busy || loading || !!pending.value} onClick={() => setConfirm(d)}>Unpair {d.name}</Button></li>)}</ul>
    {code && <div className="callout"><p><strong>{expired ? "Pairing code expired" : <code tabIndex={0}>{code.code}</code>}</strong></p>{!expired && <><p>In VS Code or Cursor, run <span>Assistant: Pair with the assistant</span> and enter this code.</p><p className="muted">Expires in {Math.max(0, Math.ceil((Date.parse(code.expires_at) - now) / 60_000))} minutes. The code is not saved in browser storage.</p><Button onClick={() => { if (!navigator.clipboard) { setError("Clipboard access is unavailable. Select and copy the displayed code."); return; } void navigator.clipboard.writeText(code.code).then(() => setStatus("Pairing code copied."), () => setError("Couldn't copy. Select and copy the displayed code.")); }}>Copy pairing code</Button></>}</div>}
    {pending.value && <div className="callout"><p>A previous editor request is unconfirmed. A pairing code may have been created but cannot be recovered; unused codes expire after ten minutes.</p><Button disabled={busy || loading} onClick={() => void check()}>Check paired editors</Button><Button disabled={busy || loading} onClick={() => { pending.clear(); setError(null); setStatus("Previous request acknowledged. Review paired editors before making a new request."); }}>I checked; allow a new action</Button></div>}
    {pending.status === "unavailable" && <p className="muted">This browser cannot retain request recovery. Keep this screen open until the change is confirmed.</p>}
    <details><summary>Install the editor extension</summary><p>Build the extension in <code>ide-extension</code> using its README, then choose Extensions → Install from VSIX in VS Code or Cursor. Reload the editor and run Assistant: Pair with the assistant. Pairing alone does not share a folder.</p></details>
    <p role="status">{status}</p>
    {confirm && <Dialog title={`Unpair ${confirm.name}?`} busy={busy} onClose={() => setConfirm(null)}><p>This removes the editor's access and pauses its linked folders. Files in your practice folder remain unchanged.</p><div className="form-actions"><Button disabled={busy} onClick={() => setConfirm(null)}>Keep editor paired</Button><Button busy={busy} onClick={() => void run("revoke", confirm)}>Unpair editor</Button></div></Dialog>}
  </section>;
}
