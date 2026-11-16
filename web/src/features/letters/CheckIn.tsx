import { useState } from "react";
import { newRequestId } from "../../api/client";
import { checkInCommitment, lettersChanged, type Commitment } from "../../api/letters";
import { Link } from "../../router";
import { Button } from "../../ui/Button";

const OUTCOMES = [
  ["done", "Done"],
  ["partly", "Partly"],
  ["skipped", "Didn't happen"],
] as const;
const LABEL = { done: "Done", partly: "Partly done", skipped: "Didn't happen" } as const;

/** One step from a letter: how did it go? His answer goes into later letters. */
export function CheckIn({ commitment, onDone, showLetter = false }: { commitment: Commitment; onDone?: (c: Commitment) => void; showLetter?: boolean }) {
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestId] = useState(newRequestId);
  const [saved, setSaved] = useState<Commitment | null>(commitment.outcome ? commitment : null);
  if (saved?.outcome) {
    return <div className="letter-check-in is-done" aria-label={`Check-in for ${commitment.title}`}>
      <p><strong>{commitment.title}</strong> · {LABEL[saved.outcome]}</p>
      {saved.words && <p className="muted">“{saved.words}”</p>}
    </div>;
  }
  const send = async (outcome: (typeof OUTCOMES)[number][0]) => {
    setBusy(true); setError("");
    try {
      const result = await checkInCommitment(commitment.action_id, { outcome, words: words.trim(), request_id: requestId });
      setSaved(result); onDone?.(result); lettersChanged();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save that. Try again."); }
    finally { setBusy(false); }
  };
  return <div className="letter-check-in" aria-label={`Check-in for ${commitment.title}`}>
    <p><strong>{commitment.title}</strong>{showLetter && <> · from <Link to={`/letters/${commitment.letter_id}`}>{commitment.correspondent ? `a letter from ${commitment.correspondent}` : "a letter"}</Link></>}</p>
    <label>In your words (optional)<input value={words} maxLength={600} onChange={e => setWords(e.target.value)} placeholder="What happened?" /></label>
    <div className="letter-check-in-actions" role="group" aria-label="How did it go?">
      {OUTCOMES.map(([outcome, label]) => <Button key={outcome} variant="outline" disabled={busy} onClick={() => void send(outcome)}>{label}</Button>)}
    </div>
    {error && <p role="alert">{error}</p>}
  </div>;
}
