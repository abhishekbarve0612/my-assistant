import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ApiError, acceptMailItem, connectMail, disconnectMail, dismissMailItem, getMail, listMailItems, listWorkspaces, scanMail, setMailLabel,
} from "../../api/client";
import type { MailItem, MailStatus, Workspace } from "../../api/contracts";
import { Button } from "../../ui/Button";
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

  const load = useCallback(async () => {
    setNotice(null);
    try {
      const [status, pending, spaces] = await Promise.all([getMail(), listMailItems(), listWorkspaces()]);
      setMail(status); setLabel(status.label); setItems(pending); setWorkspaces(spaces);
      setWorkspaceId((current) => current || spaces[0]?.id || "");
    } catch (failure) {
      setNotice({ message: message(failure, "Couldn't load the Gmail connection."), action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const run = async (work: () => Promise<void>, fallback: string) => {
    setBusy(true); setNotice(null);
    try { await work(); } catch (failure) { setNotice({ message: message(failure, fallback) }); } finally { setBusy(false); }
  };

  const connect = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const { auth_url } = await connectMail(label.trim() || "Assistant");
      window.open(auth_url, "_blank", "noopener");
      setNotice({ message: "Finish connecting in the new tab, then come back here." });
    }, "Couldn't start connecting.");
  };
  const saveLabel = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => { setMail(await setMailLabel(label.trim())); setNotice({ message: "Label saved. The next scan reads it." }); }, "Couldn't save the label.");
  };
  const scan = () => void run(async () => { setMail(await scanMail()); setNotice({ message: "Checking your label now. New suggestions show up here." }); }, "Couldn't start a check.");
  const disconnect = () => void run(async () => { setMail(await disconnectMail(keepTodos)); setItems([]); }, "Couldn't disconnect.");
  const accept = (item: MailItem) => void run(async () => {
    await acceptMailItem(item.id, workspaceId);
    setItems((current) => current.filter((i) => i.id !== item.id));
    setNotice({ message: `Added a to-do due ${item.due_date}.` });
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
    <Notice notice={notice} tone="info" />
    {mail.state === "needs_reconnect" && <p className="callout">Google's sign-in has expired (in testing mode it lasts a week). Connect again to keep reading your label.</p>}
    {connected
      ? <form className="settings-form" onSubmit={saveLabel} noValidate>
        <Field label="Gmail label to read" hint="Only mail with this label is read. A Gmail filter can add it for you.">
          <input value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <div className="form-actions">
          <Button type="submit" variant="outline" busy={busy}>Save label</Button>
          <Button type="button" variant="outline" busy={busy} onClick={scan}>Check now</Button>
          <span className="muted">{mail.last_scan_at ? `Last checked ${new Date(mail.last_scan_at).toLocaleString()}` : "Not checked yet"}</span>
        </div>
      </form>
      : <form className="settings-form" onSubmit={connect} noValidate>
        <Field label="Gmail label to read" hint="Only mail with this label is read. Nothing else in your inbox is opened.">
          <input value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <div className="form-actions"><Button type="submit" variant="outline" busy={busy}>Connect Gmail</Button></div>
      </form>}

    {items.length > 0 && <div className="mail-items">
      <h3>Suggested from your mail</h3>
      {workspaces.length > 1 && <Field label="Add to-dos to">
        <select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}>
          {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
        </select>
      </Field>}
      <ul className="plain-list">{items.map((item) => <li key={item.id} className="mail-item">
        <p><strong>{KINDS[item.kind]}: {item.title}</strong>, by {item.due_date}{item.amount && ` (${item.amount})`}</p>
        <blockquote>{item.quote}</blockquote>
        <div className="form-actions">
          <Button type="button" variant="primary" busy={busy} disabled={!workspaceId} onClick={() => accept(item)}>Add to-do</Button>
          <Button type="button" variant="ghost" busy={busy} onClick={() => dismiss(item)}>Dismiss</Button>
          <a href={item.link} target="_blank" rel="noopener noreferrer">Open in Gmail</a>
        </div>
      </li>)}</ul>
    </div>}

    {mail.state !== "disconnected" && <div className="form-actions">
      <label><input type="checkbox" checked={keepTodos} onChange={(e) => setKeepTodos(e.target.checked)} /> Keep to-dos I added from mail</label>
      <Button type="button" variant="outline" busy={busy} onClick={disconnect}>Disconnect Gmail</Button>
    </div>}
  </>;
}
