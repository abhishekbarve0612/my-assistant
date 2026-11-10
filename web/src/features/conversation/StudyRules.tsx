import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { getThreadRules, putThreadRules, putWorkspaceRules, resetThreadRules, type StudyRule, type ThreadRules } from "../../api/modes";
import { Button } from "../../ui/Button";
import "./modes.css";

const MAX_RULES = 8;

/** The owner's standing rules for this workspace's study chats ("don't explain up front"),
 *  sent with every message. A chat can use its own list instead. */
export function StudyRules({ threadId, workspaceId, suggested, onSuggestionHandled }: { threadId: string; workspaceId: string; suggested?: string | null; onSuggestionHandled: () => void }) {
  const [view, setView] = useState<ThreadRules | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => getThreadRules(threadId).then(setView).catch(() => setView(null)), [threadId]);
  useEffect(() => { void load(); }, [load]);
  if (!view) return null;
  const texts = view.rules.map((r: StudyRule) => r.text);
  const save = async (next: string[]) => {
    setError(null);
    try {
      if (view.override) setView(await putThreadRules(threadId, next));
      else { await putWorkspaceRules(workspaceId, next); await load(); }
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save the rules."); }
  };
  const add = async (text: string) => { const t = text.trim(); if (t && !texts.includes(t)) await save([...texts, t]); setDraft(""); };
  return <details className="study-rules">
    <summary>Study rules{texts.length ? ` (${texts.length})` : ""}{view.override ? " · this chat only" : ""}</summary>
    <p className="muted">Sent with every message in {view.override ? "this chat" : "this workspace's study chats"}.</p>
    {texts.length > 0 && <ul className="rule-list">{texts.map((rule) => <li key={rule}><span>{rule}</span>
      <Button type="button" variant="ghost" aria-label={`Remove rule: ${rule}`} onClick={() => void save(texts.filter((t) => t !== rule))}>Remove</Button></li>)}</ul>}
    {texts.length < MAX_RULES && <form className="rule-add" onSubmit={(event) => { event.preventDefault(); void add(draft); }}>
      <label className="sr-only" htmlFor={`rule-${threadId}`}>New rule</label>
      <input id={`rule-${threadId}`} value={draft} maxLength={200} placeholder="For example: give feedback after every answer" onChange={(event) => setDraft(event.target.value)} />
      <Button type="submit" variant="outline" disabled={!draft.trim()}>Add rule</Button>
    </form>}
    <p className="rule-scope">{view.override
      ? <Button type="button" variant="ghost" onClick={() => void resetThreadRules(threadId).then(setView)}>Use the workspace's rules again</Button>
      : <Button type="button" variant="ghost" onClick={() => void putThreadRules(threadId, texts).then(setView)}>Use different rules in this chat only</Button>}</p>
    {error && <p className="error-text" role="alert">{error}</p>}
    {suggested && !texts.includes(suggested) && <p className="rule-offer" role="status">Keep this as a rule? “{suggested}”
      <Button type="button" variant="outline" onClick={() => void add(suggested).then(onSuggestionHandled)}>Add rule</Button>
      <Button type="button" variant="ghost" onClick={onSuggestionHandled}>No thanks</Button></p>}
  </details>;
}
