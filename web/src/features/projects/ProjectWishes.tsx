import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { addPracticeWish, listPracticeWishes, setPracticeWishState, type NewPracticeWish, type PracticeWish, type ProjectTask } from "../../api/projectPractice";
import { readDraft, useStoredDraft } from "../../drafts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
const key = "projects:wishes";
interface Draft { text: string; pending: NewPracticeWish | null }
const valid = (v: unknown): v is Draft => !!v && typeof v === "object" && "text" in v && typeof v.text === "string" && "pending" in v && (v.pending === null || typeof v.pending === "object" && "text" in v.pending && typeof v.pending.text === "string" && !("closest_task_id" in v.pending));
export function ProjectWishes({ tasks = [] }: { tasks?: ProjectTask[] }) {
  const [opened, setOpened] = useState(false);
  return <details onToggle={(e) => { if (e.currentTarget.open) setOpened(true); }}><summary>Practice wishes</summary><p>If a topic comes up that the available tasks don't cover, save it here for later. A wish doesn't start a task or ask a model to generate one.</p>{opened && <Wishes tasks={tasks} />}</details>;
}
function Wishes({ tasks }: { tasks: ProjectTask[] }) {
  const draft = useStoredDraft<Draft>(key, { text: "", pending: null }, valid);
  const current = useRef(draft); current.current = draft;
  const [items, setItems] = useState<PracticeWish[] | null>(null); const [error, setError] = useState(""); const [busy, setBusy] = useState(false); const [version, setVersion] = useState(0);
  const writer = useRef<AbortController | null>(null);
  useEffect(() => () => writer.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController(); setError(""); setItems(null);
    listPracticeWishes(controller.signal).then((found) => {
      if (controller.signal.aborted) return; setItems(found);
      const saved = readDraft(key, valid);
      if (saved?.pending && found.some((w) => w.state === "open" && w.text.trim().toLowerCase() === saved.pending!.text.trim().toLowerCase())) {
        current.current.setValue({ text: "", pending: null });
      }
    }, () => { if (!controller.signal.aborted) setError("Couldn't load practice wishes. Refresh before making more changes."); });
    return () => controller.abort();
  }, [version]);
  const mutate = async (payload: NewPracticeWish | { id: string; state: PracticeWish["state"] }) => {
    if (writer.current) return;
    const saved = readDraft(key, valid);
    if (saved && JSON.stringify(saved) !== JSON.stringify(current.current.value)) { current.current.setValue(saved); setError("Newer wish text from another tab was loaded. Review it first."); return; }
    const controller = new AbortController(); writer.current = controller; setBusy(true); setError("");
    const adding = "text" in payload;
    if (adding) current.current.setValue({ text: payload.text, pending: payload });
    try {
      const result = adding ? await addPracticeWish(payload, controller.signal) : await setPracticeWishState(payload.id, payload.state, controller.signal);
      if (controller.signal.aborted) return;
      setItems((old) => [result, ...(old ?? []).filter((w) => w.id !== result.id)]);
      if (adding) { const persisted = readDraft(key, valid); if (persisted?.pending?.text === payload.text) current.current.setValue({ text: "", pending: null }); }
    } catch (e) {
      if (controller.signal.aborted) return;
      const definite = e instanceof ApiError && e.status >= 400 && e.status < 500;
      if (adding && definite && readDraft(key, valid)?.pending?.text === payload.text) current.current.setValue({ text: payload.text, pending: null });
      setError(adding && !definite ? "Couldn't confirm the wish. Refresh wishes to check before retrying the original text. Nothing is resent automatically." : adding ? (e as Error).message : "Couldn't confirm the wish update. Refresh wishes before making another change.");
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(false); }
  };
  return <section aria-label="Saved practice wishes">
    <Notice notice={error ? { message: error } : null} />
    <Button disabled={busy} onClick={() => setVersion((v) => v + 1)}>Refresh wishes</Button>
    {items === null && !error && <Loading label="Loading practice wishes…" />}
    <form onSubmit={(e) => { e.preventDefault(); if (!busy && !draft.value.pending && items !== null && !error && draft.value.text.trim()) void mutate({ text: draft.value.text.trim() }); }}>
      <Field label="What would you like to practise?" hint="Up to 500 characters."><textarea maxLength={500} disabled={busy || !!draft.value.pending} value={draft.value.text} onChange={(e) => draft.setValue({ text: e.target.value, pending: null })} /></Field>
      <Button type="submit" disabled={busy || !!draft.value.pending || items === null || !!error || !draft.value.text.trim()}>Save practice wish</Button>
    </form>
    {draft.value.pending && <div className="callout"><p>The original wish save is unconfirmed. Its text is preserved. Refresh to check the saved list before explicitly retrying.</p><Button disabled={busy || items === null} onClick={() => void mutate(draft.value.pending!)}>Retry original wish save</Button></div>}
    {draft.status === "unavailable" && <p role="status">Wish recovery cannot survive closing this page. Keep it open until confirmed.</p>}
    {items?.length === 0 && <p>No saved practice wishes.</p>}
    <ul className="plain-list">{items?.map((wish) => { const closest = tasks.find((t) => t.id === wish.closest_task_id); return <li key={wish.id}><p>{wish.text} · {wish.state}</p>{closest ? <a href={`#project-task-${encodeURIComponent(closest.id)}`}>Closest available task: {closest.title}</a> : wish.closest_task_id && <p className="muted">Closest task {wish.closest_task_id} isn't in the loaded task list.</p>}{wish.state === "open" && <div><Button disabled={busy || !!error || !!draft.value.pending} onClick={() => void mutate({ id: wish.id, state: "done" })}>Mark done</Button><Button disabled={busy || !!error || !!draft.value.pending} onClick={() => void mutate({ id: wish.id, state: "dropped" })}>Drop wish</Button></div>}</li>; })}</ul>
  </section>;
}
