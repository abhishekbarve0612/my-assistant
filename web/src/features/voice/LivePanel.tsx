import { useState, type CSSProperties, type FormEvent } from "react";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import type { LivePhase, LiveVoice } from "./useLiveVoice";
import "./live-voice.css";

const LABELS: Record<Exclude<LivePhase, "off">, string> = {
  starting: "Opening the microphone…",
  listening: "Listening…",
  hearing: "Hearing you…",
  transcribing: "Writing it down…",
  thinking: "Thinking…",
  speaking: "Speaking…",
};

/** Takes the composer's place while live voice is on; the conversation above stays visible. */
export function LivePanel({ live, interview, interruptBySpeaking }: { live: LiveVoice; interview: boolean; interruptBySpeaking: boolean }) {
  const [text, setText] = useState("");
  const phase = live.phase === "off" ? "starting" : live.phase;
  const replying = phase === "speaking" || phase === "thinking";
  const busy = phase === "thinking" || phase === "starting";

  const submitText = (event?: FormEvent) => {
    event?.preventDefault();
    if (!text.trim() || busy) return;
    live.sendText(text);
    setText("");
  };

  return <section className={`live-panel is-${phase}`} aria-label="Live voice">
    <div className="live-indicator" aria-hidden="true" style={{ "--live-level": phase === "hearing" || phase === "listening" ? live.level : 0 } as CSSProperties}>
      <Icon name="live" size={22} />
    </div>
    <div className="live-state">
      <p className="live-phase" role="status">{LABELS[phase]}</p>
      {live.partial && (phase === "hearing" || phase === "transcribing" || phase === "thinking")
        && <p className="live-partial" aria-live="polite">{live.partial}</p>}
      {replying && <p className="live-help">{interruptBySpeaking ? "Start talking or tap Interrupt to cut in." : "Tap Interrupt to cut in."}</p>}
      {live.idleLeft !== null && <p className="live-help" role="status">Turning off in {live.idleLeft} s unless you speak.</p>}
    </div>
    <div className="live-actions">
      {phase === "hearing" && <Button onClick={live.sendNow}>Send now</Button>}
      {replying && <Button onClick={live.interrupt}>Interrupt</Button>}
      <Button variant="primary" onClick={live.end}><Icon name="stop" size={18} />End live voice</Button>
    </div>
    <form className="live-input-row" onSubmit={submitText}>
      <input
        type="text"
        className="live-text-input"
        placeholder="Type or dictate with WhisperFlow / Mac STT…"
        value={text}
        disabled={busy}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            submitText();
          }
        }}
        aria-label="Spoken turn text"
      />
      <Button type="submit" disabled={!text.trim() || busy}>Send</Button>
    </form>
    <p className="live-commands">Say “stop listening” to end{interview ? ", or “next question”, “a hint”, “pause”, “repeat the question”." : "."}</p>
  </section>;
}
