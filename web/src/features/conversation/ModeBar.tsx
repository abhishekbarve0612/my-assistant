import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import type { Thread } from "../../api/contracts";
import { listModes, setThreadMode, type ModeHint, type StudyMode } from "../../api/modes";
import { paths, Link } from "../../router";
import { Button } from "../../ui/Button";
import "./modes.css";

let cached: StudyMode[] | null = null;

/** What this chat is for: one chip per study mode above the message box. A hint from the
 *  last message ("teach me", "interview me") shows as a one-tap offer; nothing switches by
 *  itself. */
export function ModeBar({ thread, mode, onMode, hint, onHandled, disabled }: { thread: Thread; mode: string; onMode: (mode: string) => void; hint: ModeHint | null; onHandled: () => void; disabled?: boolean }) {
  const [modes, setModes] = useState<StudyMode[]>(cached ?? []);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (cached) return;
    let live = true;
    listModes().then((found) => { cached = found.items; if (live) setModes(found.items); }).catch(() => undefined);
    return () => { live = false; };
  }, []);
  const choose = async (name: string) => {
    if (name === mode) return;
    setError(null);
    try { await setThreadMode(thread.id, name); onMode(name); onHandled(); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't change the mode."); }
  };
  if (modes.length === 0) return null;
  const offered = hint?.mode ? modes.find((m) => m.name === hint.mode && m.name !== mode) : undefined;
  return <div className="mode-bar">
    <div role="group" aria-label="Chat mode" className="mode-chips">
      {modes.map((m) => <Button key={m.name} type="button" variant={m.name === mode ? "primary" : "outline"} aria-pressed={m.name === mode} title={m.hint} disabled={disabled} onClick={() => void choose(m.name)}>{m.label}</Button>)}
      <Link className="button button-outline" to={paths.interviewFor(thread.workspace_id)} title="A timed interview with scored feedback, typed or spoken">Mock interview</Link>
    </div>
    {hint?.mode === "interview" && <p className="mode-offer" role="status">
      Start a mock interview? <Link className="button button-outline" to={paths.interviewFor(thread.workspace_id)}>Open the interview setup</Link>
      <Button type="button" variant="ghost" onClick={onHandled}>No thanks</Button>
    </p>}
    {offered && <p className="mode-offer" role="status">
      Switch to <strong>{offered.label}</strong>? <Button type="button" variant="outline" onClick={() => void choose(offered.name)}>Yes, switch</Button>
      <Button type="button" variant="ghost" onClick={onHandled}>No thanks</Button>
    </p>}
    {error && <p className="error-text" role="alert">{error}</p>}
  </div>;
}
