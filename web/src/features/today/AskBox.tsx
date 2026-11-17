import { useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { ApiError, createThread, createTurn, listThreads, newRequestId } from "../../api/client";
import { openPersonalSpace } from "../../api/mentor";
import type { Thread, ThreadRole, Workspace } from "../../api/contracts";
import { navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";

const EVERYDAY = "me";
// Roles an everyday question can continue in; practice threads (interviews, DSA) are left alone.
const OPEN_ROLES: ThreadRole[] = ["tutor", "study", "coach", "thinking_partner"];

/**
 * One box at the top of Today: type, press Enter, and the reply opens in Talk or in a workspace.
 * It starts the turn here, so the conversation page only has to follow the running reply.
 */
export function AskBox({ workspaces, placeholder = "Ask anything, or tell me what's on your mind…" }: { workspaces: Workspace[] | null; placeholder?: string }) {
  const id = useId();
  const [text, setText] = useState("");
  const [target, setTarget] = useState(EVERYDAY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async () => {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true); setError(null);
    try {
      if (target === EVERYDAY) {
        const space = await openPersonalSpace();
        await createTurn(space.thread.id, message, "mentor", newRequestId());
        navigate(paths.chat);
      } else {
        const thread = await threadFor(target, message);
        await createTurn(thread.id, message, thread.role, newRequestId());
        navigate(paths.thread(target, thread.id));
      }
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't send that. Your message is still here.");
      setBusy(false);
    }
  };

  const submit = (event: FormEvent) => { event.preventDefault(); void send(); };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); }
  };

  return <form className="ask-box card" onSubmit={submit} aria-label="Ask the assistant">
    <label htmlFor={`${id}-text`} className="sr-only">Ask anything</label>
    <textarea id={`${id}-text`} rows={2} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown}
      placeholder={placeholder} disabled={busy} />
    <div className="ask-box-row">
      <label htmlFor={`${id}-target`} className="sr-only">Where to ask</label>
      <select id={`${id}-target`} value={target} onChange={(e) => setTarget(e.target.value)} disabled={busy}>
        <option value={EVERYDAY}>Everyday (Talk)</option>
        {workspaces?.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
      </select>
      <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}><Icon name="send" size={18} /><span>Send</span></Button>
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
  </form>;
}

/** The newest ordinary thread in the workspace, or a new tutor thread named after the question. */
async function threadFor(workspaceId: string, message: string): Promise<Thread> {
  const threads = await listThreads(workspaceId);
  const open = [...threads].reverse().find((t) => OPEN_ROLES.includes(t.role));
  if (open) return open;
  const title = message.length > 60 ? `${message.slice(0, 57).trimEnd()}…` : message;
  return createThread(workspaceId, title, "tutor");
}
