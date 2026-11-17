import { useRef, useState, type FormEvent } from "react";
import { ApiError, createThread, newRequestId, setIntention } from "../../api/client";
import type { Thread, ThreadRole } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { ROLES } from "../conversation/ConversationView";

/** State lives outside the dialog: closing setup keeps unfinished writing. */
export function NewThreadDialog({ workspaceId, open, onClose, onCreated }: {
  workspaceId: string; open: boolean; onClose: () => void; onCreated: (thread: Thread) => void;
}) {
  const [title, setTitle] = useState("");
  const [role, setRole] = useState<ThreadRole>("tutor");
  const [aim, setAim] = useState("");
  const [setup, setSetup] = useState(false);
  const [requestId, setRequestId] = useState(newRequestId);
  const [aimRequestId, setAimRequestId] = useState(newRequestId);
  const [created, setCreated] = useState<Thread | null>(null);
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const [error, setError] = useState<string | null>(null);

  const finish = (thread: Thread) => {
    onCreated(thread);
    setTitle(""); setAim(""); setSetup(false); setCreated(null); setError(null);
    setRequestId(newRequestId()); setAimRequestId(newRequestId());
    onClose();
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting.current || !title.trim()) return;
    submitting.current = true; setBusy(true); setError(null);
    let thread = created;
    try {
      if (!thread) {
        thread = await createThread(workspaceId, title.trim(), role, requestId);
        setCreated(thread);
      }
      if (aim.trim()) await setIntention(thread.id, aim.trim(), aimRequestId);
      finish(thread);
    } catch (failure) {
      const message = failure instanceof ApiError ? failure.message : "Couldn't confirm the save. Try again.";
      setError(thread ? `Your conversation is ready, but we couldn't confirm its aim. ${message}` : message);
    } finally { submitting.current = false; setBusy(false); }
  };

  if (!open) return null;
  return <Dialog title="New conversation" busy={busy} onClose={onClose} className="thread-creation-dialog">
    <form className="new-thread-form" onSubmit={submit}>
      <p className="muted">A fresh conversation in this subject. You can change its settings any time.</p>
      <Field label="Conversation name"><input placeholder="What's it about?" maxLength={200} value={title} disabled={busy || !!created}
        onChange={event => { setTitle(event.target.value); setRequestId(newRequestId()); }} /></Field>
      <Field label="Start as" hint={ROLES.find(option => option.id === role)?.description}><select value={role} disabled={busy || !!created}
        onChange={event => { setRole(event.target.value as ThreadRole); setRequestId(newRequestId()); }}>
        {ROLES.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
      </select></Field>
      <details open={setup} onToggle={event => setSetup(event.currentTarget.open)} className="new-thread-setup">
        <summary>Set up this session</summary>
        <Field label="Session aim (optional)" hint="Give this conversation a direction. You can add or change it later."><input maxLength={300} value={aim} disabled={busy}
          placeholder="What would you like to work towards?" onChange={event => { setAim(event.target.value); setAimRequestId(newRequestId()); }} /></Field>
        <p className="muted">Your subject explanation preferences carry over. Editor tools are available in Conversation settings.</p>
      </details>
      <Notice notice={error ? { message: error } : null} />
      <div className="form-actions">
        {created && <Button disabled={busy} onClick={() => finish(created)}>Open conversation</Button>}
        <Button type="submit" variant="primary" busy={busy} disabled={!title.trim()}>{created ? "Save aim and open chat" : "Start chat"}</Button>
      </div>
    </form>
  </Dialog>;
}
