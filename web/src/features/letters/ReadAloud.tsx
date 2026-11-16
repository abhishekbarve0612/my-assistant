import { useEffect, useRef, useState } from "react";
import { getVoiceStatus, speakReply } from "../../api/voice";
import { Button } from "../../ui/Button";

/**
 * Read a reply aloud in its correspondent's voice (letters step 3). Uses the local speech
 * server when it answers, else the browser's own speech. The Write page has no speech.
 */
export function ReadAloud({ text, voice, label = "Read aloud" }: { text: string; voice: string | null | undefined; label?: string }) {
  const [state, setState] = useState<"idle" | "loading" | "playing">("idle");
  const [error, setError] = useState("");
  const audio = useRef<HTMLAudioElement | null>(null);
  const url = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const stop = () => {
    abort.current?.abort(); abort.current = null;
    audio.current?.pause(); audio.current = null;
    if (url.current) { URL.revokeObjectURL(url.current); url.current = null; }
    if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel();
    setState("idle");
  };
  useEffect(() => stop, []);
  const play = async () => {
    setError(""); setState("loading");
    const controller = new AbortController(); abort.current = controller;
    try {
      const status = await getVoiceStatus(controller.signal);
      if (status.server.reachable && !status.server.fallback) {
        const blob = await speakReply(text, { ...status.settings, voice: voice ?? status.settings.voice }, controller.signal);
        if (controller.signal.aborted) return;
        url.current = URL.createObjectURL(blob);
        const el = new Audio(url.current); audio.current = el;
        el.onended = () => stop();
        setState("playing"); await el.play();
      } else if (typeof speechSynthesis !== "undefined") {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.rate = status.settings.speed; utterance.onend = () => setState("idle");
        setState("playing"); speechSynthesis.speak(utterance);
      } else { setState("idle"); setError("Read aloud isn't available here."); }
    } catch (e) {
      if (controller.signal.aborted) return;
      setState("idle"); setError(e instanceof Error ? e.message : "Couldn't read it aloud.");
    }
  };
  return <span className="letter-read-aloud">
    {state === "idle" ? <Button onClick={() => void play()}>{label}</Button> : <Button onClick={stop}>{state === "loading" ? "Preparing… (stop)" : "Stop reading"}</Button>}
    {error && <span role="alert" className="muted"> {error}</span>}
  </span>;
}
