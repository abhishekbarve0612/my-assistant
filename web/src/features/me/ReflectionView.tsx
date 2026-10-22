import { useEffect, useId, useState, type FormEvent } from "react";
import { ApiError, addReflection, listReflections } from "../../api/client";
import type { Reflection } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";

/** Personal reflections, kept as the owner wrote them. */
export function ReflectionView() {
  const headingId = useId();
  const [items, setItems] = useState<Reflection[]>([]);
  const [message, setMessage] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { listReflections().then(setItems, () => setItems([])); }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!message.trim()) return;
    setBusy(true); setError(null);
    try {
      const saved = await addReflection(message.trim(), next.trim() || undefined);
      setItems((previous) => [saved, ...previous]);
      setMessage(""); setNext("");
    } catch (failure) {
      setError(failure instanceof ApiError ? `${failure.message} Your words are still here.` : "Couldn't keep that. Your words are still here.");
    } finally { setBusy(false); }
  };

  return <section className="settings-section" aria-labelledby={headingId}>
    <h2 id={headingId}>Reflections</h2>
    <p className="section-intro">A private place to think out loud. These stay personal and never show in a workspace.</p>
    <form className="settings-form" onSubmit={submit}>
      <Field label="What's on your mind?"><textarea rows={3} value={message} maxLength={4000} onChange={(e) => setMessage(e.target.value)} /></Field>
      <Field label="One next step (optional)"><input value={next} maxLength={300} onChange={(e) => setNext(e.target.value)} /></Field>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!message.trim()}>Keep this</Button></div>
    </form>
    {items.length > 0 && <ul className="reflection-list">
      {items.map((item) => <li key={item.id}>
        <p className="eyebrow">{new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(item.created_at))}</p>
        <p className="reflection-text">{item.summary}</p>
        {item.next_step && <p className="muted">Next: {item.next_step}</p>}
        {item.care_response && <p className="care" role="note">{item.care_response}</p>}
      </li>)}
    </ul>}
  </section>;
}
