import { useCallback, useEffect, useRef, useState } from "react";
import { transcribeAudio } from "../../api/voice";

interface Recording {
  controller: AbortController; stream: MediaStream | null; recorder: MediaRecorder | null;
  chunks: Blob[]; bytes: number;
}
export function useRecordedInput(enabled: boolean, language: string | null, onText: (text: string) => void) {
  const [status, setStatus] = useState<"idle" | "starting" | "recording" | "transcribing">("idle");
  const [error, setError] = useState<string | null>(null);
  const session = useRef<Recording | null>(null);
  const handler = useRef(onText); handler.current = onText;
  const supported = enabled && typeof window.MediaRecorder === "function" && typeof navigator.mediaDevices?.getUserMedia === "function";
  const release = useCallback((update: boolean) => {
    const owned = session.current; session.current = null;
    if (owned) {
      owned.controller.abort();
      if (owned.recorder) {
        owned.recorder.onstop = null; owned.recorder.ondataavailable = null; owned.recorder.onerror = null;
        try { if (owned.recorder.state !== "inactive") owned.recorder.stop(); } catch { /* Already stopped. */ }
      }
      owned.stream?.getTracks().forEach((track) => track.stop());
      owned.stream = null; owned.chunks = [];
    }
    if (update) setStatus("idle");
  }, []);
  const cancel = useCallback(() => release(true), [release]);
  useEffect(() => () => release(false), [release]);
  useEffect(() => { if (!enabled) cancel(); }, [enabled, cancel]);
  useEffect(() => {
    const visibility = () => { if (document.visibilityState === "hidden") cancel(); };
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, [cancel]);

  const toggle = async () => {
    const running = session.current;
    if (running) {
      if (running.recorder?.state === "recording") {
        try { running.recorder.stop(); running.stream?.getTracks().forEach((track) => track.stop()); running.stream = null; }
        catch { cancel(); setError("Recording could not finish. Your draft is kept; try again."); }
      } else cancel();
      return;
    }
    if (!supported) return;
    const owned: Recording = { controller: new AbortController(), stream: null, recorder: null, chunks: [], bytes: 0 };
    session.current = owned; setStatus("starting"); setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (session.current !== owned) { stream.getTracks().forEach((track) => track.stop()); return; }
      owned.stream = stream;
      const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"].find((type) => MediaRecorder.isTypeSupported(type));
      const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      owned.recorder = recorder;
      recorder.ondataavailable = (event) => {
        if (session.current !== owned || !event.data.size) return;
        owned.bytes += event.data.size;
        if (owned.bytes > 25 * 1024 * 1024) { cancel(); setError("That recording is too long. Your draft is kept; record a shorter clip."); return; }
        owned.chunks.push(event.data);
      };
      recorder.onerror = () => { if (session.current === owned) { cancel(); setError("Recording stopped unexpectedly. Your draft is kept."); } };
      recorder.onstop = () => {
        if (session.current !== owned) return;
        owned.stream?.getTracks().forEach((track) => track.stop()); owned.stream = null;
        const audio = new Blob(owned.chunks, { type: recorder.mimeType || mime || "audio/webm" });
        setStatus("transcribing");
        void transcribeAudio(audio, language, owned.controller.signal).then((text) => {
          if (session.current !== owned) return;
          if (text) handler.current(text);
          else setError("No speech was found. Your draft is kept; try again or type instead.");
        }).catch((failure) => {
          if (session.current === owned && !owned.controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Couldn't transcribe the recording. Your draft is kept.");
        }).finally(() => { if (session.current === owned) cancel(); });
      };
      recorder.start(1000); setStatus("recording");
    } catch (failure) {
      if (session.current !== owned) return;
      cancel();
      setError(failure instanceof DOMException && (failure.name === "NotAllowedError" || failure.name === "SecurityError")
        ? "Recording needs microphone permission. Allow it in browser settings, or continue typing."
        : "No microphone could be opened. Connect one or continue typing.");
    }
  };
  return { supported, status, active: status !== "idle", error, clearError: () => setError(null), toggle, cancel };
}
