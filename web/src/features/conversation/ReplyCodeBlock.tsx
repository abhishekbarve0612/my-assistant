import { useId, useMemo, useRef, useState } from "react";
import type { Tokens } from "marked";
import { Button } from "../../ui/Button";
import { codeParts } from "./codeHighlight";

/** Edits live only in this mounted code box. The assistant message is never mutated or executed. */
export function ReplyCodeBlock({ token, streaming }: { token: Pick<Tokens.Code, "lang" | "text">; streaming: boolean }) {
  const language = token.lang?.trim().split(/\s+/)[0].slice(0, 40) ?? "";
  const label = language ? `${language} code` : "Code example";
  const actionLabel = language ? `${language} code` : "code";
  const source = `${language}\0${token.text}`;
  const [draft, setDraft] = useState<{ source: string; text: string } | null>(null);
  const [editingSource, setEditingSource] = useState<string | null>(null);
  const editing = editingSource === source && !streaming;
  const text = draft?.source === source ? draft.text : token.text;
  const changed = text !== token.text;
  const parts = useMemo(() => codeParts(text, language), [text, language]);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const description = useId();
  const highlight = useRef<HTMLPreElement>(null);
  const copy = async () => {
    setBusy(true); setStatus("");
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(text);
      setStatus("Code copied.");
    } catch { setStatus("Copy is unavailable here. Select the code and copy it."); }
    finally { setBusy(false); }
  };
  return <div className="reply-code">
    <div className="reply-code-bar">
      <span>{language || "Code"}{streaming ? " · Writing…" : changed ? " · Edited" : ""}</span>
      <div className="reply-code-actions">
        {(editing || changed) && <Button aria-label={`Reset original ${actionLabel}`} disabled={!changed || streaming} onClick={() => { setDraft(null); setStatus(""); }}>Reset original</Button>}
        <Button aria-label={`${editing ? "Done editing" : "Edit"} ${actionLabel}`} disabled={streaming} onClick={() => { setEditingSource(editing ? null : source); setStatus(""); }}>{editing ? "Done" : "Edit"}</Button>
        <Button aria-label={`Copy ${changed ? "edited " : ""}${actionLabel}`} disabled={streaming} busy={busy} onClick={() => void copy()}>{changed ? "Copy edited code" : "Copy code"}</Button>
      </div>
    </div>
    <div className={`reply-code-body${editing ? " is-editing" : ""}`} role={editing ? "region" : undefined} aria-label={editing ? label : undefined}>
      <pre ref={highlight} tabIndex={editing ? undefined : 0} role={editing ? undefined : "region"} aria-label={editing ? undefined : label} aria-hidden={editing || undefined}><code>{parts.map((part, index) => part.kind ? <span className={`syntax-${part.kind}`} key={index}>{part.text}</span> : part.text)}</code>{editing && text.endsWith("\n") ? " " : null}</pre>
      {editing && <textarea autoFocus aria-label={`${language || "Plain text"} code editor`} aria-describedby={description}
        value={text} spellCheck={false} autoCapitalize="off" autoCorrect="off" wrap="off"
        onChange={event => { setDraft({ source, text: event.target.value }); setStatus(""); }}
        onScroll={event => { if (highlight.current) { highlight.current.scrollTop = event.currentTarget.scrollTop; highlight.current.scrollLeft = event.currentTarget.scrollLeft; } }} />}
    </div>
    {(editing || changed) && <p id={description} className="code-copy-status">Temporary edits. The saved reply stays unchanged.</p>}
    {status && <p className="code-copy-status" role="status">{status}</p>}
  </div>;
}
