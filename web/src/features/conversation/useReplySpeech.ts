import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/errors";
import { getVoiceStatus, speakReply, type VoiceStatus } from "../../api/voice";
import { speechParts, speechText } from "./speechText";

interface Playback { controller: AbortController; audio: HTMLAudioElement | null; utterance: SpeechSynthesisUtterance | null }
const browserSupported = () => typeof window.speechSynthesis?.speak === "function" && typeof window.SpeechSynthesisUtterance === "function";
const aborted = () => new DOMException("Reading stopped", "AbortError");

function playAudio(audio: HTMLAudioElement, signal: AbortSignal, playing: () => void) {
  return new Promise<void>((resolve, reject) => {
    const cleanup = () => { audio.onended = null; audio.onerror = null; signal.removeEventListener("abort", cancel); };
    const cancel = () => { cleanup(); audio.pause(); reject(aborted()); };
    audio.onended = () => { cleanup(); resolve(); };
    audio.onerror = () => { cleanup(); reject(new Error("The audio could not be played. Try read-aloud again.")); };
    signal.addEventListener("abort", cancel, { once: true });
    if (signal.aborted) { cancel(); return; }
    void audio.play().then(() => { if (!signal.aborted) playing(); }, () => { cleanup(); reject(new Error("Your browser blocked audio. Choose Read aloud to try again.")); });
  });
}
function playBrowser(utterance: SpeechSynthesisUtterance, signal: AbortSignal, playing: () => void) {
  return new Promise<void>((resolve, reject) => {
    const cleanup = () => { utterance.onend = null; utterance.onerror = null; signal.removeEventListener("abort", cancel); };
    const cancel = () => { cleanup(); reject(aborted()); };
    utterance.onend = () => { cleanup(); resolve(); };
    utterance.onerror = () => { cleanup(); reject(new Error("Browser read-aloud stopped. Choose Read aloud to try again.")); };
    signal.addEventListener("abort", cancel, { once: true });
    if (signal.aborted) { cancel(); return; }
    try { window.speechSynthesis.speak(utterance); playing(); }
    catch { cleanup(); reject(new Error("Read-aloud is unavailable in this browser.")); }
  });
}

export function useReplySpeech(active: boolean) {
  const [data, setData] = useState<VoiceStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [reading, setReading] = useState<{ key: string; phase: "loading" | "playing" } | null>(null);
  const resource = useRef<Playback | null>(null);
  const reader = useRef<AbortController | null>(null);
  const release = useCallback((update: boolean) => {
    const owned = resource.current; resource.current = null;
    if (owned) {
      owned.controller.abort(); owned.audio?.pause();
      if (owned.utterance) window.speechSynthesis?.cancel();
    }
    if (update) setReading(null);
  }, []);
  const stop = useCallback(() => release(true), [release]);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    setLoading(true);
    try { const loaded = await getVoiceStatus(controller.signal); if (!controller.signal.aborted) { setData(loaded); setError(null); } }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Couldn't check voice availability."); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); release(false); }; }, [load, release]);
  useEffect(() => { if (!active) stop(); }, [active, stop]);
  useEffect(() => {
    const visibility = () => { if (document.visibilityState === "hidden") stop(); };
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, [stop]);

  const play = useCallback(async (key: string, markdown: string) => {
    if (!data?.settings.enabled || !active || document.visibilityState === "hidden") return;
    stop(); setError(null); setNotice("");
    const chunks = speechParts(speechText(markdown));
    if (!chunks.length) { setError("There is nothing to read aloud in this reply."); return; }
    const owned: Playback = { controller: new AbortController(), audio: null, utterance: null };
    resource.current = owned;
    const signal = owned.controller.signal;
    const playing = () => { if (resource.current === owned) setReading({ key, phase: "playing" }); };
    let browser = !data.server.configured || !data.server.reachable || data.server.fallback === "browser";
    setReading({ key, phase: "loading" });
    try {
      for (const text of chunks) {
        if (signal.aborted) return;
        let audio: Blob | null = null;
        if (!browser) {
          try { audio = await speakReply(text, data.settings, signal); }
          catch (failure) {
            if (signal.aborted) return;
            if (!(failure instanceof ApiError) || failure.details.fallback !== "browser") throw failure;
            browser = true; setNotice("Using browser read-aloud because the local speech server is unavailable.");
          }
        }
        if (signal.aborted) return;
        if (audio) {
          const url = URL.createObjectURL(audio);
          try { owned.audio = new Audio(url); await playAudio(owned.audio, signal, playing); }
          finally { owned.audio = null; URL.revokeObjectURL(url); }
        } else {
          if (!browserSupported()) throw new Error("Read-aloud is unavailable in this browser. Configure local speech in Voice settings.");
          const utterance = new SpeechSynthesisUtterance(text);
          utterance.rate = data.settings.speed;
          utterance.lang = data.settings.language === "hi" ? "hi-IN" : data.settings.language === "en" ? "en-IN" : data.settings.language ?? navigator.language;
          owned.utterance = utterance;
          await playBrowser(utterance, signal, playing);
          owned.utterance = null;
        }
      }
    } catch (failure) { if (!signal.aborted && resource.current === owned) setError(failure instanceof Error ? failure.message : "Couldn't read this reply aloud."); }
    finally { if (resource.current === owned) { resource.current = null; setReading(null); } }
  }, [data, active, stop]);
  return { data, loading, error, notice, reading, play, stop, reload: load, clearError: () => setError(null), browserSupported: browserSupported() };
}

export type ReplySpeech = ReturnType<typeof useReplySpeech>;
