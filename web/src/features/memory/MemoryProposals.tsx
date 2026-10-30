import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, newRequestId } from "../../api/client";
import { decideMemoryProposal, listMemoryProposals, recordsChanged, RECORDS_CHANGED, type MemoryProposal } from "../../api/memoryProposals";
import { useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { BASIS_LABELS } from "./MemoryBasis";

interface Draft { base: string; text: string; requestId: string; pending: "accept" | "dismiss" | null }
const valid = (v: unknown): v is Draft => !!v && typeof v === "object" && "base" in v && typeof v.base === "string" && "text" in v && typeof v.text === "string" && "requestId" in v && typeof v.requestId === "string" && "pending" in v && [null, "accept", "dismiss"].includes(v.pending as null);

/** Personal proposals have a separate owner surface; no implicit approval on read. */
export function MemoryProposals({ personal }: { personal: boolean }) {
  const [items, setItems] = useState<MemoryProposal[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState("");
  const reader = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setLoading(true); setError(null);
    try {
      const all = await listMemoryProposals(controller.signal);
      if (controller.signal.aborted) return false;
      setItems(all.filter((p) => p.personal === personal && p.state === "proposed")); return true;
    } catch (e) { if (!controller.signal.aborted) setError(e instanceof ApiError ? e.message : "Couldn't load proposed memories. Nothing has been accepted."); return false; }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, [personal]);
  useEffect(() => {
    void load(); const refresh = () => { void load(); };
    window.addEventListener(RECORDS_CHANGED, refresh);
    const visible = () => { if (document.visibilityState === "visible") refresh(); };
    document.addEventListener("visibilitychange", visible);
    return () => { reader.current?.abort(); window.removeEventListener(RECORDS_CHANGED, refresh); document.removeEventListener("visibilitychange", visible); };
  }, [load]);
  const resolved = (id: string, result: string) => { setItems((old) => old?.filter((p) => p.id !== id) ?? null); setStatus(result); recordsChanged(); };
  return <section className="today-section" aria-label={personal ? "Personal memory proposals" : "Learning memory proposals"}>
    <h2>Remember this?</h2><p className="muted">Review what the assistant proposes to remember. Nothing is stored as memory until you accept it.</p>
    <Notice notice={error ? { message: error, action: { label: "Retry proposed memories", run: () => void load() } } : null} />
    {items === null && !error && <Loading label="Loading proposed memories…" />}
    {items?.length === 0 && <p className="muted">No {personal ? "personal" : "learning"} memories waiting for approval.</p>}
    <div className="card-list single">{items?.map((proposal) => <MemoryCard key={proposal.id} proposal={proposal} locked={loading || !!error} onCheck={load} onResolved={resolved} />)}</div>
    <p role="status">{status}</p>
  </section>;
}

function MemoryCard({ proposal, locked, onCheck, onResolved }: { proposal: MemoryProposal; locked: boolean; onCheck: () => Promise<boolean>; onResolved: (id: string, result: string) => void }) {
  const initial = useRef<Draft>({ base: proposal.text, text: proposal.text, requestId: newRequestId(), pending: null });
  const draft = useStoredDraft(`memory-proposal:${proposal.id}`, initial.current, valid);
  const value = draft.value.base === proposal.text ? draft.value : initial.current;
  const [editing, setEditing] = useState(draft.recovered && value.text !== proposal.text);
  const [busy, setBusy] = useState(false); const writer = useRef<AbortController | null>(null);
  const [error, setError] = useState<string | null>(null); const [checked, setChecked] = useState(false);
  const disabled = locked || busy || value.pending !== null;
  useEffect(() => () => writer.current?.abort(), []);
  const decide = async (action: "accept" | "dismiss") => {
    if (disabled || writer.current) return;
    const text = value.text.trim(); if (action === "accept" && (!text || text.length > 1000)) return;
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError(null); setChecked(false);
    const pending = { ...value, pending: action }; draft.setValue(pending);
    try {
      await decideMemoryProposal(proposal.id, action, value.requestId, action === "accept" && text !== proposal.text ? text : undefined, controller.signal);
      if (!controller.signal.aborted) { draft.clear(); onResolved(proposal.id, action === "accept" ? "Memory accepted." : "Proposal dismissed."); }
    } catch (e) {
      if (!controller.signal.aborted) {
        const uncertain = !(e instanceof ApiError) || e.code === "offline" || e.status >= 500 || e.code === "conflict";
        if (!uncertain) draft.setValue({ ...pending, pending: null });
        setError(uncertain ? "Couldn't confirm the result. Check saved proposals before making another change; nothing will be resent automatically." : e.message);
      }
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  const check = async () => { if (await onCheck()) setChecked(true); };
  return <article className="card" aria-label={`Remember: ${proposal.text}`}>
    <p>{proposal.text}</p><p className="muted">{proposal.personal ? "Personal" : "Learning"} · Proposed from {proposal.origin === "session" ? "a session" : "a conversation"}</p>
    <p className="muted">{BASIS_LABELS[proposal.basis ?? "legacy_unknown"]}</p>
    {proposal.update_record_id && <p className="callout">New evidence for an existing memory. Review it before replacing the earlier version.</p>}
    {proposal.refs?.length ? <p className="muted">Based on {proposal.refs.length} saved reference(s), subject to your review.</p> : null}
    {editing ? <form className="correct-form" noValidate onSubmit={(e: FormEvent) => { e.preventDefault(); void decide("accept"); }}>
      <Field label="Memory text" hint="Up to 1,000 characters."><textarea rows={3} disabled={disabled} maxLength={1000} value={value.text} onChange={(e) => draft.setValue({ ...value, text: e.target.value, requestId: newRequestId() })} /></Field>
      <div className="card-actions"><Button type="submit" variant="primary" busy={busy} disabled={disabled || !value.text.trim()}>Save and remember</Button><Button disabled={disabled} onClick={() => { draft.setValue({ ...value, text: proposal.text, requestId: newRequestId(), pending: null }); setEditing(false); }}>Cancel correction</Button></div>
    </form> : <div className="card-actions"><Button variant="primary" disabled={disabled} busy={busy} onClick={() => void decide("accept")}>Remember</Button><Button disabled={disabled} onClick={() => setEditing(true)}>Correct</Button><Button disabled={disabled} onClick={() => void decide("dismiss")}>Not now</Button></div>}
    <Notice notice={error ? { message: error } : null} />
    {value.pending && <div className="card-actions"><p className="muted">An earlier {value.pending === "accept" ? "acceptance" : "dismissal"} is unconfirmed.</p><Button disabled={busy || locked} onClick={() => void check()}>Check saved proposals</Button>{checked && <Button disabled={busy || locked} onClick={() => { draft.setValue({ ...value, pending: null }); setError(null); setChecked(false); }}>Still pending; keep editing</Button>}</div>}
    {draft.status === "unavailable" && <p className="muted">Draft recovery is unavailable. Keep this page open until this proposal is resolved.</p>}
  </article>;
}
