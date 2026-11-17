import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  addPreference, ApiError, closeIntention, convertTangent, decidePreference, decideTangent, getIntention, listPreferences, listTangents, newRequestId,
  parkTangent, setIntention,
} from "../../api/client";
import type { Intention, Preference, PreferencePreset, Tangent } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { useStoredDraft } from "../../drafts";

interface FocusDraft { text: string; requestId: string }
const isFocusDraft = (value: unknown): value is FocusDraft => !!value && typeof value === "object"
  && "text" in value && typeof value.text === "string" && "requestId" in value && typeof value.requestId === "string";
function useFocusDraft(key: string) {
  const [initial] = useState<FocusDraft>(() => ({ text: "", requestId: newRequestId() }));
  return useStoredDraft(key, initial, isFocusDraft);
}

const PRESET_LABELS: Record<PreferencePreset, string> = {
  shorter: "Shorter", longer: "More depth", more_examples: "More examples", code_first: "Code first",
  diagrams: "Diagrams", analogies: "Analogies", step_by_step: "Step by step",
};

/**
 * What this session is for, and what's set aside for later. The intention steers every reply
 * until he marks it. The assistant only offers to park a tangent or remember how he likes
 * things explained; neither sticks until he taps it.
 *
 * `refreshKey` changes when a reply finishes, so new offers from that reply show up.
 */
export function FocusPanel({ workspaceId, threadId, refreshKey, onThreadsChanged }: {
  workspaceId: string; threadId: string; refreshKey: number; onThreadsChanged?: () => void;
}) {
  const [intention, setCurrent] = useState<Intention | null | undefined>(undefined);
  const [tangents, setTangents] = useState<Tangent[]>([]);
  const [preferences, setPreferences] = useState<Preference[]>([]);
  const [customPreference, setCustomPreference] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadNotice, setLoadNotice] = useState<NoticeState | null>(null);
  const [busy, setBusy] = useState(false);
  const operation = useRef(false);
  const generation = useRef(0);
  const mounted = useRef(true);

  const load = useCallback(async () => {
    const token = ++generation.current;
    setLoading(true); setLoadNotice(null);
    try {
      const [found, parked, prefs] = await Promise.all([getIntention(threadId), listTangents(workspaceId, threadId), listPreferences(workspaceId)]);
      if (!mounted.current || token !== generation.current) return;
      setCurrent(found); setTangents(parked); setPreferences(prefs);
    } catch {
      if (mounted.current && token === generation.current) setLoadNotice({
        message: "Couldn't refresh session controls. Previously loaded values may be out of date. You can keep chatting.",
        action: { label: "Retry session controls", run: () => void load() },
      });
    } finally { if (mounted.current && token === generation.current) setLoading(false); }
  }, [workspaceId, threadId]);
  useEffect(() => {
    mounted.current = true; void load();
    return () => { mounted.current = false; ++generation.current; };
  }, [load, refreshKey]);

  const run = async (work: () => Promise<unknown>, done = "") => {
    if (operation.current) return false;
    operation.current = true;
    ++generation.current;
    setBusy(true); setLoading(false); setError(null); setStatus("");
    try {
      await work();
      if (!mounted.current) return true;
      setStatus(done || "Session controls updated.");
      await load();
      return true;
    } catch (failure) {
      if (mounted.current) setError(failure instanceof ApiError ? failure.message : "Couldn't confirm the save. Your writing is kept; try again.");
      return false;
    } finally {
      operation.current = false;
      if (mounted.current) setBusy(false);
    }
  };

  const offers = tangents.filter((t) => t.state === "proposed");
  const parked = tangents.filter((t) => t.state === "parked");
  const proposedPrefs = preferences.filter((p) => p.state === "proposed");
  const activePrefs = preferences.filter((p) => p.state === "active");

  return <section className="focus-panel" aria-label="Session focus">
    <Notice notice={loadNotice} />
    {loading && intention === undefined && <Loading label="Loading session controls…" />}
    <fieldset className="focus-controls" disabled={busy || loading || loadNotice !== null}>
    <legend className="sr-only">Session controls</legend>
    <IntentionRow intention={intention} threadId={threadId} onSet={(text, requestId) => run(() => setIntention(threadId, text, requestId), "Aim saved. It applies from the next reply.")}
      onClose={(value) => run(() => closeIntention(threadId, value, newRequestId()), "Marked. The next reply won't steer by it.")} />

    {offers.map((offer) => <div key={offer.id} className="focus-offer" role="group" aria-label="Offer to park a tangent">
      <p><strong>Park this for later?</strong> {offer.text}</p>
      <Button type="button" variant="outline" onClick={() => void run(() => decideTangent(offer.id, "park", newRequestId()), "Parked.")}>Park it</Button>
      <Button type="button" onClick={() => void run(() => decideTangent(offer.id, "dismiss", newRequestId()))}>No thanks</Button>
    </div>)}

    {proposedPrefs.map((pref) => <div key={pref.id} className="focus-offer" role="group" aria-label="Suggested explanation preference">
      <p><strong>Remember for this workspace?</strong> {pref.text}</p>
      <Button type="button" variant="outline" onClick={() => void run(() => decidePreference(pref.id, "confirm", newRequestId()), "Remembered. It applies from the next reply.")}>Remember</Button>
      <Button type="button" onClick={() => void run(() => decidePreference(pref.id, "dismiss", newRequestId()))}>No thanks</Button>
    </div>)}

    <div className="focus-details">
      <details>
        <summary>Parked{parked.length ? ` (${parked.length})` : ""}</summary>
        {parked.length === 0 && <p className="muted">Nothing parked. Set a side question aside here so it doesn't pull the session off course.</p>}
        <ul className="plain-list">{parked.map((item) => <li key={item.id} className="parked-item">
          <span>{item.text}</span>
          <span className="card-actions">
            <Button type="button" onClick={() => void run(() => convertTangent(item.id, "todo", newRequestId()), "Added to your to-dos.")}>Make a to-do</Button>
            <Button type="button" onClick={() => void run(async () => { await convertTangent(item.id, "thread", newRequestId()); onThreadsChanged?.(); }, "Started a new conversation for it.")}>New conversation</Button>
            <Button type="button" onClick={() => void run(() => decideTangent(item.id, "done", newRequestId()))}>Done</Button>
            <Button type="button" onClick={() => void run(() => decideTangent(item.id, "dismiss", newRequestId()))}>Drop</Button>
          </span>
        </li>)}</ul>
        <ParkForm threadId={threadId} onPark={(text, requestId) => run(() => parkTangent(threadId, text, null, requestId), "Parked.")} />
      </details>
      <details id="explanation-preferences" open={window.location.hash === "#explanation-preferences" ? true : undefined}>
        <summary>How I explain things{activePrefs.length ? ` (${activePrefs.length})` : ""}</summary>
        <p className="muted">Subject defaults · These preferences apply to every conversation in this subject.</p>
        {activePrefs.length > 0 && <ul className="plain-list">{activePrefs.map((pref) => <li key={pref.id} className="parked-item">
          <span>{pref.text}</span>
          <Button type="button" onClick={() => void run(() => decidePreference(pref.id, "remove", newRequestId()), "Removed. The next reply won't use it.")}>Remove</Button>
        </li>)}</ul>}
        <div className="chip-row" role="group" aria-label="Add a preference">
          {(Object.keys(PRESET_LABELS) as PreferencePreset[]).filter((preset) => !preferences.some((p) => p.preset === preset)).map((preset) =>
            <Button key={preset} type="button" className="chip" onClick={() => void run(async () => {
              const made = await addPreference(workspaceId, { preset }, newRequestId());
              await decidePreference(made.id, "confirm", newRequestId());
            }, "Saved. It applies from the next reply.")}>{PRESET_LABELS[preset]}</Button>)}
        </div>
        <form className="correct-form" noValidate onSubmit={event => {
          event.preventDefault();
          if (!customPreference.trim() || customPreference.length > 200 || busy) return;
          void run(async () => { await addPreference(workspaceId, { text: customPreference.trim() }, newRequestId()); setCustomPreference(""); }, "Preference proposed. Confirm Remember to use it in this workspace.");
        }}>
          <label className="field"><span>Custom explanation preference</span><textarea rows={3} maxLength={200} value={customPreference} onChange={event => setCustomPreference(event.target.value)} /></label>
          <p className="muted">Paste a suggested instruction or write your own, up to 200 characters. It waits for your confirmation.</p>
          <Button type="submit" disabled={!customPreference.trim()} variant="outline">Propose preference</Button>
        </form>
      </details>
    </div>
    </fieldset>
    {error && <p className="field-error" role="alert">{error}</p>}
    <p className="focus-status muted" role="status">{busy ? "Saving session controls…" : status}</p>
  </section>;
}

function IntentionRow({ intention, threadId, onSet, onClose }: {
  intention: Intention | null | undefined; threadId: string; onSet: (text: string, requestId: string) => Promise<boolean>; onClose: (status: "met" | "partly" | "not_met") => Promise<boolean>;
}) {
  const draft = useFocusDraft(`session-aim:${threadId}`);
  const text = draft.value.text;
  const [editing, setEditing] = useState(() => !!text);
  if (intention === undefined) return null;
  const open = intention?.status === "open";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    if (await onSet(text.trim(), draft.value.requestId)) { draft.clear(); setEditing(false); }
  };

  if (open && !editing) {
    return <div className="intention-row">
      <p><span className="eyebrow">This session</span> {intention.text}</p>
      <span className="card-actions" role="group" aria-label="How did it go?">
        <Button type="button" onClick={() => void onClose("met")}>Done</Button>
        <Button type="button" onClick={() => void onClose("partly")}>Partly</Button>
        <Button type="button" onClick={() => void onClose("not_met")}>Not done</Button>
        <Button type="button" onClick={() => { draft.setValue({ text: intention.text, requestId: newRequestId() }); setEditing(true); }}>Change</Button>
      </span>
    </div>;
  }
  return <form className="intention-row" noValidate onSubmit={submit}>
    {intention && !open && <p className="muted">Last aim: {intention.text} · {intention.status_text}</p>}
    <label className="intention-label" htmlFor="intention-text">What do you want from this session?</label>
    <input id="intention-text" value={text} maxLength={300} placeholder="What do you want from this session?" onChange={(e) => draft.setValue({ text: e.target.value, requestId: newRequestId() })} />
    <Button type="submit" variant="outline" disabled={!text.trim()}>Set aim</Button>
    {editing && <Button type="button" onClick={() => { draft.clear(); setEditing(false); }}>Cancel</Button>}
    {text && draft.status === "unavailable" && <p className="muted">This browser could not store your aim draft. Save or copy it before leaving.</p>}
  </form>;
}

function ParkForm({ threadId, onPark }: { threadId: string; onPark: (text: string, requestId: string) => Promise<boolean> }) {
  const draft = useFocusDraft(`session-park:${threadId}`);
  const text = draft.value.text;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    if (await onPark(text.trim(), draft.value.requestId)) draft.clear();
  };
  return <form className="park-form" noValidate onSubmit={submit}>
    <label className="sr-only" htmlFor="park-text">Park a side question</label>
    <input id="park-text" value={text} maxLength={300} placeholder="Park a side question…" onChange={(e) => draft.setValue({ text: e.target.value, requestId: newRequestId() })} />
    <Button type="submit" disabled={!text.trim()}>Park</Button>
    {text && draft.status === "unavailable" && <p className="muted">This browser could not store your side-question draft. Save or copy it before leaving.</p>}
  </form>;
}
