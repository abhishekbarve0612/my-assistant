import { useCallback, useEffect, useRef, useState } from "react";

interface Recognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onstart: (() => void) | null;
  onresult: ((event: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  start(): void;
  stop(): void;
  abort?(): void;
}

type RecognitionConstructor = new () => Recognition;

function recognitionClass(): RecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const scope = window as unknown as { SpeechRecognition?: RecognitionConstructor; webkitSpeechRecognition?: RecognitionConstructor };
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition ?? null;
}

/** Browser speech-to-text, where available. Final phrases are handed to `onText`; nothing is sent. */
export function useSpeechInput(onText: (text: string) => void) {
  const [status, setStatus] = useState<"idle" | "starting" | "listening" | "stopping">("idle");
  const [error, setError] = useState<string | null>(null);
  const recognition = useRef<Recognition | null>(null);
  const stopping = useRef(false);
  const handler = useRef(onText);
  handler.current = onText;
  const supported = recognitionClass() !== null;

  const release = useCallback((updateState: boolean) => {
    const instance = recognition.current;
    recognition.current = null;
    stopping.current = false;
    if (instance) {
      instance.onstart = null; instance.onresult = null; instance.onend = null; instance.onerror = null;
      try { if (instance.abort) instance.abort(); else instance.stop(); } catch { /* Already ended. */ }
    }
    if (updateState) setStatus("idle");
  }, []);
  const cancel = useCallback(() => release(true), [release]);
  useEffect(() => {
    const hidden = () => { if (document.visibilityState === "hidden") release(true); };
    document.addEventListener("visibilitychange", hidden);
    return () => { document.removeEventListener("visibilitychange", hidden); release(false); };
  }, [release]);

  const toggle = () => {
    if (recognition.current) {
      if (stopping.current) return;
      stopping.current = true;
      setStatus("stopping");
      try { recognition.current.stop(); }
      catch { release(true); setError("Dictation could not finish. Your draft is kept; you can type or try again."); }
      return;
    }
    const Speech = recognitionClass();
    if (!Speech) return;
    setError(null);
    let instance: Recognition;
    try { instance = new Speech(); }
    catch { setError("Dictation could not start. Check microphone access or continue typing."); return; }
    instance.lang = navigator.language || "en-IN";
    instance.interimResults = false;
    instance.continuous = true;
    const current = () => recognition.current === instance;
    instance.onstart = () => { if (current()) setStatus(stopping.current ? "stopping" : "listening"); };
    instance.onresult = (event) => {
      if (!current()) return;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const text = result[0]?.transcript.trim();
        if (result.isFinal && text) handler.current(text);
      }
    };
    instance.onend = () => { if (current()) release(true); };
    instance.onerror = (event) => {
      if (!current()) return;
      release(true);
      if (event.error === "aborted") return;
      setError(event.error === "not-allowed" || event.error === "service-not-allowed"
        ? "Dictation needs microphone permission. Allow it in your browser’s site settings, then try again. You can keep typing."
        : event.error === "audio-capture" ? "No microphone is available. Connect one or continue typing."
          : event.error === "no-speech" ? "No speech was detected. Try dictation again or continue typing."
            : event.error === "network" ? "Dictation lost its connection. Your draft is kept; try again or continue typing."
              : "Dictation stopped unexpectedly. Your draft is kept; try again or continue typing.");
    };
    recognition.current = instance;
    stopping.current = false;
    setStatus("starting");
    try { instance.start(); }
    catch { release(true); setError("Dictation could not start. Check microphone access or continue typing."); }
  };

  return { supported, status, listening: status === "listening", active: status !== "idle", error, clearError: () => setError(null), toggle, cancel };
}
