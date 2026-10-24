import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ApiError, addReflection, listReflections, newRequestId } from "../../api/client";
import type { Reflection } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";
interface ReflectionDraft { message: string; next: string; requestId: string }
const validDraft = (value: unknown): value is ReflectionDraft => !!value && typeof value === "object" && "message" in value && typeof value.message === "string"
  && "next" in value && typeof value.next === "string" && "requestId" in value && typeof value.requestId === "string" && !!value.requestId;

/** Personal reflections, kept as the owner wrote them. */
export function ReflectionView() {
  const headingId = useId();
  const [items, setItems] = useState<Reflection[] | null>(null);
  const initial = useRef<ReflectionDraft>({ message: "", next: "", requestId: newRequestId() });
  const draft = useStoredDraft("reflection:personal", initial.current, validDraft);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [historyNotice, setHistoryNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setLoading(true); setHistoryNotice(null);
    try { const found = await listReflections(controller.signal); if (!controller.signal.aborted) setItems(found); }
    catch (failure) { if (!controller.signal.aborted) setHistoryNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load reflection history. You can still write a reflection.", action: { label: "Retry reflection history", run: () => void load() } }); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);
  const edit = (patch: Partial<Pick<ReflectionDraft, "message" | "next">>) => {
    if (writer.current) return;
    const next = { ...draft.value, ...patch, requestId: newRequestId() };
    if (!next.message && !next.next) draft.clear(); else draft.setValue(next);
    setStatus(""); setError(null);
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const value = draft.value;
    if (!value.message.trim() || writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(true); setError(null); setStatus("");
    try {
      const saved = await addReflection(value.message.trim(), value.next.trim() || undefined, value.requestId, controller.signal);
      if (controller.signal.aborted) return;
      setItems((previous) => [saved, ...(previous ?? []).filter((item) => item.id !== saved.id)]);
      draft.clear(); setStatus("Reflection saved.");
      void load();
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof ApiError ? `${failure.message} Your words are still here.` : "Couldn't confirm it was saved. Your words are still here; retry the same reflection explicitly.");
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };

  return <section className="settings-section" aria-labelledby={headingId}>
    <h2 id={headingId}>Reflections</h2>
    <p className="section-intro">A private place to think out loud. These stay personal and never show in a workspace.</p>
    <form className="settings-form" noValidate onSubmit={(event) => void submit(event)}>
      <Field label="What's on your mind?"><textarea rows={3} disabled={busy} value={draft.value.message} maxLength={4000} onChange={(e) => edit({ message: e.target.value })} /></Field>
      <Field label="One next step (optional)"><input disabled={busy} value={draft.value.next} maxLength={300} onChange={(e) => edit({ next: e.target.value })} /></Field>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!draft.value.message.trim()}>Keep this</Button>
        {(draft.value.message || draft.value.next) && <Button disabled={busy} onClick={() => { draft.clear(); setError(null); setStatus(""); }}>Discard reflection draft</Button>}
        <span className="save-status" role="status">{status}</span>
      </div>
      <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until your reflection is saved." : draft.recovered && (draft.value.message || draft.value.next) ? "Recovered your unfinished reflection." : draft.status === "saved" ? "Private draft saved on this device." : "Unfinished reflections recover on this device until saved or discarded."}</p>
    </form>
    <Notice notice={historyNotice} />
    {loading && <Loading label="Loading reflection history…" />}
    {items?.length === 0 && !loading && !historyNotice && <p className="muted">No reflections saved yet.</p>}
    {!!items?.length && <ul className="reflection-list">
      {items?.map((item) => <li key={item.id}>
        <p className="eyebrow">{new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(item.created_at))}</p>
        <p className="reflection-text">{item.summary}</p>
        {item.next_step && <p className="muted">Next: {item.next_step}</p>}
        {item.care_response && <p className="care" role="note">{item.care_response}</p>}
      </li>)}
    </ul>}
  </section>;
}
