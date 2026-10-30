import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { openPersonalSpace } from "../../api/mentor";
import type { Thread } from "../../api/contracts";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { ConversationView } from "../conversation/ConversationView";
import { useSearch } from "../../router";
import { CommunicationRehearsal } from "./CommunicationRehearsal";
import type { ShellData } from "../workspaces/WorkspaceShell";

/**
 * Talk: the everyday conversation with the assistant, outside any workspace. It is the same
 * thread Telegram writes to, so a chat started on the phone carries on here.
 */
export function ChatView({ data }: { data: ShellData }) {
  const rehearsal = new URLSearchParams(useSearch()).get("rehearsal");
  const [thread, setThread] = useState<Thread | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    if (rehearsal) return;
    setError(null);
    try { setThread((await openPersonalSpace()).thread); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't open the conversation."); }
  }, [rehearsal]);
  useEffect(() => { void load(); }, [load]);

  if (rehearsal) return <CommunicationRehearsal key={rehearsal} id={rehearsal} providerMode={data.providerMode} />;
  return <section className="workspace talk">
    <header className="workspace-header">
      <h1>Talk</h1>
      <p className="muted talk-note">Everyday questions, plans and check-ins. The same conversation as Telegram.</p>
    </header>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
    <div className="workspace-body view-conversation">
      <div className="conversation-area threads-hidden">
        {!thread && !error && <Loading />}
        {thread && <ConversationView key={thread.id} thread={thread} providerMode={data.providerMode} fixedRole="mentor"
          emptyState={<EmptyState title="Ask me anything">Plan your day, think something through, or ask a quick question. For study, open a workspace so the right material is at hand.</EmptyState>} />}
      </div>
    </div>
  </section>;
}
