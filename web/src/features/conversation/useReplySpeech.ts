import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/errors";
import { cachedReplyAudio, getVoiceStatus, saveVoiceSettings, type VoiceStatus } from "../../api/voice";
import { ReplyPlayer, type ReadingPhase } from "../voice/replyPlayer";

const browserSupported = () => typeof window.speechSynthesis?.speak === "function" && typeof window.SpeechSynthesisUtterance === "function";
export function useReplySpeech(active: boolean) {
  const [data, setData] = useState<VoiceStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [speedPending, setSpeedPending] = useState(false);
  const [speedUncertain, setSpeedUncertain] = useState(false);
  const [reading, setReading] = useState<{ key: string; phase: ReadingPhase } | null>(null);
  const resource = useRef<{ key: string; player: ReplyPlayer } | null>(null);
  const settings = useRef(data); settings.current = data;
  const reader = useRef<AbortController | null>(null);
  const rateWriter = useRef<AbortController | null>(null);
  const release = useCallback((update: boolean) => {
    const owned = resource.current; resource.current = null;
    owned?.player.stop();
    if (update) setReading(null);
  }, []);
  const stop = useCallback(() => release(true), [release]);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    setLoading(true);
    try { const loaded = await getVoiceStatus(controller.signal); if (!controller.signal.aborted) { setData(loaded); setError(null); setSpeedUncertain(false); } }
    catch (failure) { if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Couldn't check voice availability."); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); rateWriter.current?.abort(); release(false); }; }, [load, release]);
  useEffect(() => { if (!active || data && !data.settings.enabled) stop(); }, [active, data?.settings.enabled, stop]);
  useEffect(() => {
    const visibility = () => { if (document.visibilityState === "hidden") stop(); };
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("assistant:audio-clear", stop);
    window.addEventListener("assistant:unauthenticated", stop);
    return () => {
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("assistant:audio-clear", stop);
      window.removeEventListener("assistant:unauthenticated", stop);
    };
  }, [stop]);

  const play = useCallback((key: string, markdown: string, done = true) => {
    const current = settings.current;
    if (!current?.settings.enabled || !active || document.visibilityState === "hidden") return;
    stop(); setError(null); setNotice("");
    let browser = !current.server.configured || !current.server.reachable || current.server.fallback === "browser";
    const player = new ReplyPlayer({
      speed: current.settings.speed,
      language: current.settings.language === "hi" ? "hi-IN" : current.settings.language === "en" ? "en-IN" : current.settings.language ?? navigator.language,
      synthesize: async (text, signal) => {
        if (browser) return null;
        try { return await cachedReplyAudio(text, current.settings, current.server, signal); }
        catch (failure) {
          if (!signal.aborted && failure instanceof ApiError && failure.details.fallback === "browser") {
            browser = true; setNotice("Using browser read-aloud because the local speech server is unavailable."); return null;
          }
          throw failure;
        }
      },
      state: phase => { if (resource.current?.player === player) setReading(phase ? { key, phase } : null); },
      error: failure => { if (resource.current?.player === player) setError(failure instanceof Error ? failure.message : "Couldn't read this reply aloud."); },
    });
    resource.current = { key, player };
    setReading({ key, phase: "loading" });
    player.update(markdown, done);
  }, [active, stop]);
  const update = useCallback((key: string, text: string, done: boolean) => {
    if (resource.current?.key === key) resource.current.player.update(text, done);
  }, []);
  const pause = useCallback(() => resource.current?.player.pause(), []);
  const resume = useCallback(() => resource.current?.player.resume(), []);
  const setSpeed = useCallback(async (speed: number) => {
    const current = settings.current;
    if (!current || rateWriter.current || speedUncertain || speed < .5 || speed > 2) return;
    resource.current?.player.setSpeed(speed);
    setSpeedPending(true);
    const previous = current.settings.speed;
    const controller = new AbortController(); rateWriter.current = controller;
    setData(value => value ? { ...value, settings: { ...value.settings, speed } } : value);
    try {
      const saved = await saveVoiceSettings({ speed }, controller.signal);
      if (!controller.signal.aborted) setData(value => value ? { ...value, settings: saved } : value);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setSpeedUncertain(true);
        setNotice("Playback speed changed for this reading, but couldn't confirm it was saved. Check Voice settings before changing it again.");
        setData(value => value ? { ...value, settings: { ...value.settings, speed: previous } } : value);
      }
    } finally { if (rateWriter.current === controller) rateWriter.current = null; if (!controller.signal.aborted) setSpeedPending(false); }
  }, [speedUncertain]);
  return { speedPending: speedPending || speedUncertain, data, loading, error, notice, reading, play, update, stop, pause, resume, setSpeed, reload: load, clearError: () => setError(null), browserSupported: browserSupported() };
}
export type ReplySpeech = ReturnType<typeof useReplySpeech>;
