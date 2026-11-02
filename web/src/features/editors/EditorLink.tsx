import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { changeFolderLink, checkFolderStep, getFolderLink, getFolderState, shareFolder, type EditorTarget, type FolderLink, type FolderState } from "../../api/editors";
import { useStoredDraft } from "../../drafts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import "./editor-link.css";

interface Pending { action: "watch" | "check" | "pause" | "resume" | "end"; requestId: string; root: string }
const validPending = (v: unknown): v is Pending | null => v === null || !!v && typeof v === "object" && "action" in v && ["watch", "check", "pause", "resume", "end"].includes(String(v.action)) && "requestId" in v && typeof v.requestId === "string" && "root" in v && typeof v.root === "string";

/** One shared folder controller; reading status never submits code or starts a model. */
export function EditorLink({ kind, targetId, blocked = false, revealFeedback = true, onChecked }: {
  kind: EditorTarget; targetId: string; blocked?: boolean; revealFeedback?: boolean; onChecked?: () => void | Promise<void>;
}) {
  const key = `editor-link:${kind}:${targetId}`;
  const pending = useStoredDraft<Pending | null>(`${key}:pending`, null, validPending);
  const folder = useStoredDraft(`${key}:folder`, "", (v): v is string => typeof v === "string");
  const [link, setLink] = useState<FolderLink | null>(null); const [state, setState] = useState<FolderState | null>(null);
  const [loading, setLoading] = useState(true); const [fresh, setFresh] = useState(false); const [unavailable, setUnavailable] = useState(false);
  const [error, setError] = useState<string | null>(null); const [status, setStatus] = useState(""); const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState(false); const [confirm, setConfirm] = useState(false);
  const reader = useRef<AbortController | null>(null); const writer = useRef<AbortController | null>(null);
  const load = useCallback(async (details = false) => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller; setLoading(true); setFresh(false); setError(null);
    try {
      const found = await getFolderLink(kind, targetId, controller.signal);
      if (controller.signal.aborted) return false;
      if (found && (found.target.kind !== kind || found.target.id !== targetId)) throw new Error("Unexpected folder target");
      setLink(found); setUnavailable(false);
      if (details && found) {
        const detail = await getFolderState(found.id, controller.signal);
        if (controller.signal.aborted) return false;
        setState(detail);
      } else setState(null);
      setFresh(true); return true;
    } catch (e) {
      if (!controller.signal.aborted) {
        if (e instanceof ApiError && e.code === "route_missing") setUnavailable(true);
        else setError(e instanceof ApiError ? e.message : "Couldn't check the linked folder. Refresh before changing it.");
      }
      return false;
    } finally { if (!controller.signal.aborted) setLoading(false); }
  }, [kind, targetId]);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  const locked = loading || busy || !fresh || pending.value !== null || blocked;
  const run = async (action: Pending["action"]) => {
    if (locked || writer.current || action === "watch" && !folder.value.trim()) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setStatus(""); setChecked(false);
    const intent: Pending = { action, requestId: newRequestId(), root: folder.value.trim() }; pending.setValue(intent);
    try {
      if (action === "watch") { const next = await shareFolder(kind, targetId, intent.root, intent.requestId, controller.signal); if (!controller.signal.aborted) { setLink(next); folder.clear(); setStatus("Folder linked read only. The host watches saved files while it is running."); } }
      else if (action === "check") { await checkFolderStep(link!.id, intent.requestId, controller.signal); if (!controller.signal.aborted) { setStatus("Step check requested. Review reads the saved files; no code was run."); try { await onChecked?.(); } catch { setStatus("Step check requested, but the workshop could not refresh. Refresh it to see the review; do not submit again."); } } }
      else { const next = await changeFolderLink(link!.id, action, controller.signal); if (!controller.signal.aborted) { setLink(next); setConfirm(false); setStatus(action === "end" ? "Folder unlinked. Local files remain unchanged." : action === "pause" ? "Folder reading paused." : "Folder reading resumed."); } }
      if (!controller.signal.aborted) { pending.clear(); setState(null); }
    } catch (e) {
      if (!controller.signal.aborted) {
        const unknown = !(e instanceof ApiError) || e.code === "offline" || e.status >= 500;
        if (!unknown) pending.clear();
        setError(unknown ? "Couldn't confirm the folder action. Check saved status before another change. Nothing will be replayed automatically." : e.message); setConfirm(false);
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const recheck = async () => { if (await load(true)) { setChecked(true); try { await onChecked?.(); } catch { setStatus("Folder status checked. Refresh the workshop separately to see its latest review."); } } };
  if (unavailable) return <p className="muted">Editor linking isn't available on this server. Your other work remains available.</p>;
  return <section className="editor-link" aria-label="Linked code">
    {loading && !link && <Loading label="Checking editor link…" />}
    <Notice notice={error ? { message: error, action: { label: "Refresh linked folder", run: () => void recheck() } } : null} />
    {link && <><p><strong>{link.label}</strong> · {link.device?.editor || "Watched folder"} · Read only · {link.state === "linked" ? "Linked" : link.state === "paused" ? "Paused" : "Ended"}</p>
      <p className="muted">{link.view === "at_end" && !link.revealed ? "Code is seen when you're done." : "Code is shared as you go."} {link.files} saved files. {link.last_sync_at ? `Last synced ${new Date(link.last_sync_at).toLocaleString()}.` : "Waiting for the first sync."}</p>
      <div className="card-actions">{link.state === "linked" && <Button disabled={locked} onClick={() => void run("pause")}>Pause folder reading</Button>}{link.state === "paused" && <Button disabled={locked} onClick={() => void run("resume")}>Resume folder reading</Button>}{link.state !== "ended" && <Button disabled={locked} onClick={() => setConfirm(true)}>Unlink folder</Button>}
        {kind === "workshop" && link.mode === "watch" && link.state !== "ended" && <Button variant="outline" disabled={locked || link.state !== "linked" || !!state?.running_turn_id} onClick={() => void run("check")}>Check my step</Button>}
        <Button disabled={busy || loading} onClick={() => void recheck()}>Refresh folder status</Button>
        {kind === "workshop" && <Link className="button button-outline" to={paths.thread(link.workspace_id, link.thread_id)}>Open editor chat</Link>}
      </div>
      {kind === "workshop" && link.mode === "watch" && <p className="muted">Check my step sends saved code for a review using your configured model and spending limits. It does not compile or run it.</p>}
      {state?.step && <ul className="plain-list">{state.step.files.map((f) => <li key={f.path}><strong>{f.exists ? "Present" : "To create"}</strong>: <code>{f.path}</code> — {f.purpose}</li>)}</ul>}
      {revealFeedback && state?.check && <p className="muted">Latest check: {state.check.state ?? "requested"}{state.check.summary ? ` · ${state.check.summary}` : ""}</p>}
      {revealFeedback && !!state?.notes.length && <ul className="plain-list">{state.notes.map((note, i) => <li key={i}><strong>{note.result.replaceAll("_", " ")}</strong>: {note.message}{note.path && <span> · <code>{note.path}</code>{note.line ? `:${note.line}` : ""}</span>}</li>)}</ul>}
    </>}
    {fresh && (!link || link.state === "ended") && <details><summary>Work in your editor</summary><p>For VS Code or Cursor, pair in <Link to="/settings#settings-editors">Editors settings</Link>, then run Assistant: Link this folder in the editor.</p><p>For Zed, IntelliJ or another editor, share one practice folder on this Mac. Only saved, permitted text files are read. Secrets, excluded files and .gitignore entries are skipped; your local files are not changed.</p>
      <form className="correct-form" noValidate onSubmit={(e) => { e.preventDefault(); void run("watch"); }}><Field label="Practice folder on this Mac" hint="Use a dedicated practice folder, not your home or the entire disk."><input disabled={locked} value={folder.value} onChange={(e) => folder.setValue(e.target.value)} placeholder="/Users/you/practice/my-task" /></Field><Button type="submit" variant="outline" disabled={locked || !folder.value.trim()}>Share this folder read only</Button></form>
    </details>}
    {pending.value && <div className="callout"><p>An earlier folder action is unconfirmed. Review saved status before another action.</p><Button disabled={busy || loading} onClick={() => void recheck()}>Check saved folder status</Button>{checked && <Button disabled={busy || loading} onClick={() => { pending.clear(); setError(null); setChecked(false); }}>I checked the saved record</Button>}</div>}
    {pending.status === "unavailable" && <p className="muted">Request recovery is unavailable after closing this page. Keep it open until the action is confirmed.</p>}
    <p role="status">{status}</p>
    {confirm && <Dialog title={`Unlink ${link?.label}?`} busy={busy} onClose={() => setConfirm(false)}><p>The assistant stops reading this folder. Local files stay where they are.</p><div className="form-actions"><Button disabled={busy} onClick={() => setConfirm(false)}>Keep folder linked</Button><Button busy={busy} onClick={() => void run("end")}>Unlink folder</Button></div></Dialog>}
  </section>;
}
