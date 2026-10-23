import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  addPreference, ApiError, closeIntention, convertTangent, decidePreference, decideTangent, getIntention, listPreferences, listTangents, newRequestId,
  parkTangent, setIntention,
} from "../../api/client";
import type { Intention, Preference, PreferencePreset, Tangent } from "../../api/contracts";
import { Button } from "../../ui/Button";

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
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    try {
      const [found, parked, prefs] = await Promise.all([getIntention(threadId), listTangents(workspaceId, threadId), listPreferences(workspaceId)]);
      setCurrent(found); setTangents(parked); setPreferences(prefs);
    } catch { /* the panel is optional; the conversation still works without it */ }
  }, [workspaceId, threadId]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const run = async (work: () => Promise<unknown>, done = "") => {
    setError(null); setStatus("");
    try { await work(); await load(); setStatus(done); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Try again."); }
  };

  const offers = tangents.filter((t) => t.state === "proposed");
  const parked = tangents.filter((t) => t.state === "parked");
  const proposedPrefs = preferences.filter((p) => p.state === "proposed");
  const activePrefs = preferences.filter((p) => p.state === "active");

  return <section className="focus-panel" aria-label="Session focus">
    <IntentionRow intention={intention} onSet={(text) => run(() => setIntention(threadId, text, newRequestId()))}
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
            <Button type="button" onClick={() => void run(async () => { await convertTangent(item.id, "thread", newRequestId()); onThreadsChanged?.(); }, "Started a new thread for it.")}>New thread</Button>
            <Button type="button" onClick={() => void run(() => decideTangent(item.id, "done", newRequestId()))}>Done</Button>
            <Button type="button" onClick={() => void run(() => decideTangent(item.id, "dismiss", newRequestId()))}>Drop</Button>
          </span>
        </li>)}</ul>
        <ParkForm onPark={(text) => run(() => parkTangent(threadId, text, null, newRequestId()), "Parked.")} />
      </details>
      <details>
        <summary>How I explain things{activePrefs.length ? ` (${activePrefs.length})` : ""}</summary>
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
      </details>
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
    <p className="sr-only" role="status">{status}</p>
  </section>;
}

function IntentionRow({ intention, onSet, onClose }: {
  intention: Intention | null | undefined; onSet: (text: string) => Promise<void>; onClose: (status: "met" | "partly" | "not_met") => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  if (intention === undefined) return null;
  const open = intention?.status === "open";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    await onSet(text.trim());
    setBusy(false); setEditing(false); setText("");
  };

  if (open && !editing) {
    return <div className="intention-row">
      <p><span className="eyebrow">This session</span> {intention.text}</p>
      <span className="card-actions" role="group" aria-label="How did it go?">
        <Button type="button" onClick={() => void onClose("met")}>Done</Button>
        <Button type="button" onClick={() => void onClose("partly")}>Partly</Button>
        <Button type="button" onClick={() => void onClose("not_met")}>Not done</Button>
        <Button type="button" onClick={() => { setText(intention.text); setEditing(true); }}>Change</Button>
      </span>
    </div>;
  }
  return <form className="intention-row" onSubmit={submit}>
    {intention && !open && <p className="muted">Last aim: {intention.text} · {intention.status_text}</p>}
    <label className="intention-label" htmlFor="intention-text">What do you want from this session?</label>
    <input id="intention-text" value={text} maxLength={300} placeholder="What do you want from this session?" onChange={(e) => setText(e.target.value)} />
    <Button type="submit" variant="outline" busy={busy} disabled={!text.trim()}>Set aim</Button>
    {editing && <Button type="button" onClick={() => setEditing(false)}>Cancel</Button>}
  </form>;
}

function ParkForm({ onPark }: { onPark: (text: string) => Promise<void> }) {
  const [text, setText] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    await onPark(text.trim());
    setText("");
  };
  return <form className="park-form" onSubmit={submit}>
    <label className="sr-only" htmlFor="park-text">Park a side question</label>
    <input id="park-text" value={text} maxLength={300} placeholder="Park a side question…" onChange={(e) => setText(e.target.value)} />
    <Button type="submit" disabled={!text.trim()}>Park</Button>
  </form>;
}
