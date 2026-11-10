import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import type { Thread } from "../../api/contracts";
import { listModes, setThreadMode, type ModeHint, type StudyMode } from "../../api/modes";
import { Button } from "../../ui/Button";
import "./modes.css";

let cached: StudyMode[] | null = null;

/** What this chat is for: one chip per study mode above the message box. A hint from the
 *  last message ("teach me", "interview me") shows as a one-tap offer; nothing switches by
 *  itself. */
export function ModeBar({ thread, hint, onHandled, disabled }: { thread: Thread; hint: ModeHint | null; onHandled: () => void; disabled?: boolean }) {
  const [modes, setModes] = useState<StudyMode[]>(cached ?? []);
  const [mode, setMode] = useState(thread.mode ?? "chat");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setMode(thread.mode ?? "chat"); }, [thread.id, thread.mode]);
  useEffect(() => {
    if (cached) return;
    let live = true;
    listModes().then((found) => { cached = found.items; if (live) setModes(found.items); }).catch(() => undefined);
    return () => { live = false; };
  }, []);
  const choose = async (name: string) => {
    if (name === mode) return;
    setError(null);
    try { await setThreadMode(thread.id, name); setMode(name); onHandled(); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't change the mode."); }
  };
  if (modes.length === 0) return null;
  const offered = hint?.mode ? modes.find((m) => m.name === hint.mode && m.name !== mode) : undefined;
  return <div className="mode-bar">
    <div role="group" aria-label="Chat mode" className="mode-chips">
      {modes.map((m) => <Button key={m.name} type="button" variant={m.name === mode ? "primary" : "outline"} aria-pressed={m.name === mode} title={m.hint} disabled={disabled} onClick={() => void choose(m.name)}>{m.label}</Button>)}
    </div>
    {offered && <p className="mode-offer" role="status">
      Switch to <strong>{offered.label}</strong>? <Button type="button" variant="outline" onClick={() => void choose(offered.name)}>Yes, switch</Button>
      <Button type="button" variant="ghost" onClick={onHandled}>No thanks</Button>
    </p>}
    {error && <p className="error-text" role="alert">{error}</p>}
  </div>;
}
