import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ApiError, acceptMailItem, connectMail, disconnectMail, dismissMailItem, getMail, listMailItems, listWorkspaces, scanMail, setMailLabel,
} from "../../api/client";
import type { MailItem, MailStatus, Workspace } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

const KINDS: Record<MailItem["kind"], string> = { bill: "Bill", renewal: "Renewal", interview: "Interview", deadline: "Deadline" };
const message = (failure: unknown, fallback: string) => (failure instanceof ApiError ? failure.message : fallback);

/** Gmail, one label, read-only (V4 task J): connect, the label, and suggested to-dos. */
export function MailSettings() {
  const [mail, setMail] = useState<MailStatus | null>(null);
  const [items, setItems] = useState<MailItem[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [label, setLabel] = useState("Assistant");
  const [keepTodos, setKeepTodos] = useState(true);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(true);
  const [status, setStatus] = useState("");
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [labelError, setLabelError] = useState<string>();
  const labelDirty = useRef(false);
  const pending = useRef(false);
  const generation = useRef(0);
  const labelInput = useRef<HTMLInputElement>(null);
  const locked = busy || refreshing;

  const load = useCallback(async (announce = false) => {
    const token = ++generation.current;
    setNotice(null); setStatus(""); setRefreshing(true);
    try {
      const [status, pending, spaces] = await Promise.all([getMail(), listMailItems(), listWorkspaces()]);
      if (token !== generation.current) return;
      setMail(status); if (!labelDirty.current) setLabel(status.label); setItems(pending); setWorkspaces(spaces);
      setWorkspaceId((current) => current || spaces[0]?.id || "");
      if (announce) setStatus("Gmail refreshed.");
    } catch (failure) {
      if (token === generation.current) setNotice({ message: message(failure, "Couldn't load the Gmail connection."), action: { label: "Retry", run: () => void load(true) } });
    } finally { if (token === generation.current) setRefreshing(false); }
  }, []);
  useEffect(() => { void load(); return () => { ++generation.current; }; }, [load]);

  const run = async (work: () => Promise<void>, fallback: string) => {
    if (pending.current || refreshing) return;
    pending.current = true; setBusy(true); setNotice(null); setStatus("");
    try { await work(); } catch (failure) { setNotice({ message: message(failure, fallback) }); } finally { pending.current = false; setBusy(false); }
  };

  const connect = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const { auth_url } = await connectMail(label.trim() || "Assistant");
      window.open(auth_url, "_blank", "noopener");
      setStatus("Finish connecting in the new tab, then choose Refresh Gmail here.");
    }, "Couldn't start connecting.");
  };
  const saveLabel = (event: FormEvent) => {
    event.preventDefault();
    if (!label.trim()) { setLabelError("Enter the Gmail label to read."); labelInput.current?.focus(); return; }
    setLabelError(undefined);
    void run(async () => { const saved = await setMailLabel(label.trim()); setMail(saved); setLabel(saved.label); labelDirty.current = false; setStatus("Label saved. The next scan reads it."); }, "Couldn't save the label.");
  };
  const scan = () => void run(async () => { setMail(await scanMail()); setStatus("Checking your label in the background. Choose Refresh Gmail to load the results."); }, "Couldn't start a check.");
  const disconnect = () => void run(async () => { setMail(await disconnectMail(keepTodos)); setItems([]); setConfirmDisconnect(false); setStatus("Gmail disconnected."); }, "Couldn't disconnect.");
  const accept = (item: MailItem) => void run(async () => {
    await acceptMailItem(item.id, workspaceId);
    setItems((current) => current.filter((i) => i.id !== item.id));
    setStatus(`Added a to-do due ${item.due_date}.`);
  }, "Couldn't add the to-do.");
  const dismiss = (item: MailItem) => void run(async () => {
    await dismissMailItem(item.id);
    setItems((current) => current.filter((i) => i.id !== item.id));
  }, "Couldn't dismiss that.");

  if (notice && !mail) return <Notice notice={notice} />;
  if (!mail) return <Loading />;
  if (!mail.configured) return <p className="callout">Gmail isn't set up: add the Google OAuth client file (the same one the calendar uses) and register the mail callback, as in docs/operations/setup.md.</p>;

  const connected = mail.state === "connected";
  return <>
    <Notice notice={confirmDisconnect ? null : notice} />
    <div className="form-actions"><Button variant="outline" busy={refreshing} disabled={busy} onClick={() => void load(true)}>Refresh Gmail</Button><span className="save-status" role="status">{status}</span></div>
    {connected && mail.problem && <p className="callout" role="alert">Mail checks are paused. {mail.problem}</p>}
    {mail.state === "needs_reconnect" && <p className="callout">Google's sign-in has expired (in testing mode it lasts a week). Connect again to keep reading your label.</p>}
    {connected
      ? <form className="settings-form" onSubmit={saveLabel} noValidate>
        <Field label="Gmail label to read" error={labelError} hint="Only mail with this label is read. A Gmail filter can add it for you.">
          <input ref={labelInput} value={label} disabled={locked} maxLength={100} onChange={(e) => { labelDirty.current = true; setLabelError(undefined); setLabel(e.target.value); }} />
        </Field>
        <div className="form-actions">
          <Button type="submit" variant="outline" busy={busy} disabled={refreshing}>Save label</Button>
          <Button type="button" variant="outline" busy={busy} disabled={refreshing} onClick={scan}>Check now</Button>
          <span className="muted">{mail.last_scan_at ? `Last checked ${new Date(mail.last_scan_at).toLocaleString()}` : "Not checked yet"}</span>
        </div>
      </form>
      : <form className="settings-form" onSubmit={connect} noValidate>
        <Field label="Gmail label to read" hint="Only mail with this label is read. Nothing else in your inbox is opened.">
          <input value={label} disabled={locked} maxLength={100} onChange={(e) => { labelDirty.current = true; setLabel(e.target.value); }} />
        </Field>
        <div className="form-actions"><Button type="submit" variant="outline" busy={busy} disabled={refreshing}>Connect Gmail</Button></div>
      </form>}

    {items.length > 0 && <div className="mail-items">
      <h3>Suggested from your mail</h3>
      {workspaces.length > 1 && <Field label="Add to-dos to">
        <select value={workspaceId} disabled={locked} onChange={(e) => setWorkspaceId(e.target.value)}>
          {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
        </select>
      </Field>}
      <ul className="plain-list">{items.map((item) => <li key={item.id} className="mail-item">
        <p><strong>{KINDS[item.kind]}: {item.title}</strong>, by {item.due_date}{item.amount && ` (${item.amount})`}</p>
        <blockquote>{item.quote}</blockquote>
        <div className="form-actions">
          <Button type="button" variant="primary" busy={busy} disabled={!workspaceId || refreshing} onClick={() => accept(item)}>Add to-do</Button>
          <Button type="button" variant="ghost" busy={busy} disabled={refreshing} onClick={() => dismiss(item)}>Dismiss</Button>
          <a href={item.link} target="_blank" rel="noopener noreferrer">Open in Gmail</a>
        </div>
      </li>)}</ul>
    </div>}

    {mail.state !== "disconnected" && <div className="form-actions">
      <label><input type="checkbox" checked={keepTodos} disabled={locked} onChange={(e) => setKeepTodos(e.target.checked)} /> Keep to-dos I added from mail</label>
      <Button type="button" variant="outline" busy={busy} disabled={refreshing} onClick={() => { if (keepTodos) disconnect(); else setConfirmDisconnect(true); }}>Disconnect Gmail</Button>
    </div>}
    {confirmDisconnect && <Dialog title="Disconnect Gmail and drop open to-dos?" busy={busy} onClose={() => { if (!busy) setConfirmDisconnect(false); }}>
      <p>This revokes Gmail access and clears extracted mail suggestions. Open to-dos added from Gmail will be marked dropped. Completed to-dos stay in your history.</p>
      <Notice notice={notice} />
      <div className="form-actions"><Button variant="outline" disabled={busy} onClick={() => setConfirmDisconnect(false)}>Cancel</Button><Button variant="primary" className="danger" busy={busy} onClick={disconnect}>Disconnect and drop to-dos</Button></div>
    </Dialog>}
  </>;
}
