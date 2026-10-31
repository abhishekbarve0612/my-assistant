import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/errors";
import { speakReply, transcribeAudio, type VoicePreferences } from "../../api/voice";
import { LIVE_RATE, newAudioContext, openMicrophone, unlockedAudio, type Microphone } from "./microphone";
import { Segmenter, encodeWav, looksComplete, type SegmentEvent } from "./segmenter";
import { liveCommand, nextPiece, type LiveCommand } from "./speakAsWritten";

/**
 * Live voice mode (voice phase 2): a hands-free loop over the ordinary conversation.
 *
 * listening → hearing (the owner talks) → transcribing (after their pause) → thinking (the
 * turn is sent) → speaking (each finished sentence is spoken while the reply is still being
 * written) → listening again. It ends when the owner ends it, says "stop listening", or stays
 * quiet for the idle time. The transcript stays in the conversation as usual.
 */
export type LivePhase = "off" | "starting" | "listening" | "hearing" | "transcribing" | "thinking" | "speaking";
export type LiveEnd = "owner" | "idle" | "hidden" | "closed" | "unavailable" | "unsent" | "error";
export interface LiveReply { key: string; text: string; done: boolean }

export interface LiveVoiceOptions {
  /** Voice is enabled and the local speech server answers. */
  available: boolean;
  /** The conversation is on screen. */
  active: boolean;
  /** Why the conversation can't take messages now (an interview paused or ended). */
  closed?: string;
  settings: VoicePreferences | null;
  interview: boolean;
  /** The newest assistant reply in the conversation, as it streams. */
  latestReply: LiveReply | null;
  /** Send the owner's spoken words as a turn, with how long they spoke; false when it wasn't accepted. */
  send: (text: string, seconds?: number) => Promise<boolean>;
  stopReply: () => Promise<boolean>;
  /** Words the speech may contain (the topic, the current question). */
  vocabulary?: string;
  /** Spoken commands other than "stop listening"; true when handled. An unhandled one is
   * sent as an ordinary message ("Can I get a hint?"), except a repeat, which re-reads the reply. */
  onCommand?: (command: LiveCommand) => boolean | Promise<boolean>;
  /** Words that could not be sent go back to the draft, so nothing said is lost. */
  onUnsent?: (text: string) => void;
}

const PARTIAL_EVERY_MS = 2200;
// After this much quiet, the words so far are checked; a finished sentence ends the turn
// without waiting out the full pause (whole-app plan R9). Interviews always wait.
const EARLY_END_MS = 500;
const PARTIAL_MAX_SECONDS = 45;
const IDLE_WARNING_MS = 10_000;
const END_TEXT: Record<Exclude<LiveEnd, "owner" | "error" | "closed">, string> = {
  idle: "Live voice turned off after a quiet spell. Start it again whenever you're ready.",
  hidden: "Live voice stopped because the app went to the background.",
  unavailable: "Live voice stopped because the speech server isn't answering.",
  unsent: "Live voice paused because that message wasn't sent. Your words are in the message box.",
};

interface Speaker {
  controller: AbortController;
  text: string; done: boolean; offset: number;
  pieces: { speech: string; audio: Promise<Blob | null> }[];
  playing: boolean;
  /** Called once everything is spoken. */
  finished: () => void;
}

export function useLiveVoice(options: LiveVoiceOptions) {
  const [phase, setPhase] = useState<LivePhase>("off");
  const [partial, setPartial] = useState("");
  const [level, setLevel] = useState(0);
  const [idleLeft, setIdleLeft] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const opts = useRef(options); opts.current = options;
  const phaseRef = useRef<LivePhase>("off");
  const mic = useRef<Microphone | null>(null);
  const context = useRef<AudioContext | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const segmenter = useRef<Segmenter | null>(null);
  const speaker = useRef<Speaker | null>(null);
  const session = useRef(0);
  const utterance = useRef(0);
  const textSending = useRef<number | null>(null);
  const lastActivity = useRef(0);
  const partialAt = useRef(0);
  const partialBusy = useRef(false);
  // The utterance whose current quiet was already checked for a finished sentence.
  const checkedQuiet = useRef(-1);
  const transcribing = useRef<AbortController | null>(null);
  const browserVoice = useRef(false);
  // The reply this loop is waiting for: the first assistant reply that isn't `before`.
  const awaiting = useRef<{ before: string | null; key: string | null } | null>(null);
  const lastSpoken = useRef("");

  const move = useCallback((next: LivePhase) => { phaseRef.current = next; setPhase(next); }, []);
  const listenMode = () => opts.current.settings?.live_interrupt === false ? "mute" : "barge";

  const silenceSpeaker = useCallback(() => {
    const owned = speaker.current; speaker.current = null;
    if (owned) owned.controller.abort();
    audio.current?.pause();
    if (browserVoice.current || typeof window.speechSynthesis?.cancel === "function") window.speechSynthesis?.cancel?.();
  }, []);

  const listen = useCallback(() => {
    if (phaseRef.current === "off") return;
    const seg = segmenter.current;
    if (seg) { seg.mode = "listen"; seg.reset(true); }
    lastActivity.current = performance.now();
    setPartial(""); move("listening");
  }, [move]);

  const end = useCallback((reason: LiveEnd = "owner", message?: string) => {
    if (phaseRef.current === "off") return;
    session.current++;
    textSending.current = null;
    transcribing.current?.abort(); transcribing.current = null;
    silenceSpeaker();
    mic.current?.stop(); mic.current = null;
    void context.current?.close().catch(() => undefined); context.current = null;
    segmenter.current = null; awaiting.current = null;
    setPartial(""); setLevel(0); setIdleLeft(null);
    if (reason === "error") setError(message ?? "Live voice stopped.");
    else if (reason === "closed") setNotice(`Live voice stopped. ${message ?? ""}`.trim());
    else if (reason !== "owner") setNotice(message ?? END_TEXT[reason]);
    move("off");
  }, [move, silenceSpeaker]);

  /** Speak markdown that may still be growing; `finished` runs once it has all been heard. */
  const speak = useCallback((text: string, done: boolean, finished: () => void) => {
    let owned = speaker.current;
    if (!owned) {
      owned = { controller: new AbortController(), text, done, offset: 0, pieces: [], playing: false, finished };
      speaker.current = owned;
    }
    owned.text = text; owned.done = done; owned.finished = finished;
    const current = owned;
    const signal = current.controller.signal;
    const fill = () => {
      while (current.pieces.length < 2) {
        const piece = nextPiece(current.text, current.offset, current.done);
        if (piece.next <= current.offset) break;
        current.offset = piece.next;
        if (piece.speech) current.pieces.push({ speech: piece.speech, audio: synthesize(piece.speech, signal) });
      }
    };
    const pump = async () => {
      if (current.playing) return;
      current.playing = true;
      try {
        for (fill(); current.pieces.length && !signal.aborted; fill()) {
          const piece = current.pieces.shift()!;
          const sound = await piece.audio;
          if (signal.aborted) return;
          fill();
          if (phaseRef.current === "thinking" || phaseRef.current === "listening") move("speaking");
          lastSpoken.current = piece.speech;
          // One piece that won't play is skipped; the rest of the reply is still spoken.
          try { await (sound ? playBlob(sound, signal) : playBrowser(piece.speech, signal)); }
          catch (failure) { if (!signal.aborted) setNotice(failure instanceof Error ? failure.message : "A sentence couldn't be played."); }
        }
      } finally { current.playing = false; }
      if (!signal.aborted && current.done && current.offset >= current.text.length && !current.pieces.length && speaker.current === current) {
        speaker.current = null; current.finished();
      }
    };
    fill(); void pump();
  // synthesize, playBlob and playBrowser only read refs, so they needn't be dependencies.
  }, [move]);

  async function synthesize(text: string, signal: AbortSignal): Promise<Blob | null> {
    const settings = opts.current.settings;
    if (browserVoice.current || !settings) return null;
    try { return await speakReply(text, settings, signal); }
    catch (failure) {
      if (signal.aborted) return null;
      if (failure instanceof ApiError && failure.details.fallback === "browser") {
        browserVoice.current = true; setNotice("Speaking with the browser's voice: the local speech server stopped answering.");
      } else setNotice(failure instanceof Error ? failure.message : "A sentence couldn't be spoken.");
      return null;
    }
  }
  function playBlob(sound: Blob, signal: AbortSignal) {
    const element = audio.current ?? new Audio();
    audio.current = element;
    const url = URL.createObjectURL(sound);
    return new Promise<void>((resolve, reject) => {
      const done = () => { element.onended = null; element.onerror = null; signal.removeEventListener("abort", stop); URL.revokeObjectURL(url); };
      const stop = () => { done(); element.pause(); resolve(); };
      element.onended = () => { done(); resolve(); };
      element.onerror = () => { done(); reject(new Error("A sentence couldn't be played.")); };
      signal.addEventListener("abort", stop, { once: true });
      element.src = url;
      void element.play()?.catch(() => { done(); reject(new Error("The browser blocked audio. Tap End and start live voice again.")); });
    });
  }
  function playBrowser(text: string, signal: AbortSignal) {
    return new Promise<void>((resolve) => {
      if (typeof window.speechSynthesis?.speak !== "function" || typeof window.SpeechSynthesisUtterance !== "function") { resolve(); return; }
      const spoken = new SpeechSynthesisUtterance(text);
      const settings = opts.current.settings;
      spoken.rate = settings?.speed ?? 1;
      if (settings?.language) spoken.lang = settings.language === "hi" ? "hi-IN" : settings.language === "en" ? "en-IN" : settings.language;
      const done = () => { signal.removeEventListener("abort", stop); resolve(); };
      const stop = () => { window.speechSynthesis.cancel(); done(); };
      spoken.onend = done; spoken.onerror = done;
      signal.addEventListener("abort", stop, { once: true });
      window.speechSynthesis.speak(spoken);
    });
  }

  /** Read text aloud in live mode (an interview question), then listen. */
  const say = useCallback((text: string) => {
    if (phaseRef.current === "off" || !text.trim()) return;
    silenceSpeaker();
    const seg = segmenter.current;
    if (seg) { seg.reset(); seg.mode = listenMode(); }
    move("speaking");
    speak(text, true, listen);
  }, [listen, move, silenceSpeaker, speak]);

  /** Stop the reply (or a question being read) and listen. */
  const interrupt = useCallback(() => {
    if (phaseRef.current !== "speaking" && phaseRef.current !== "thinking") return;
    silenceSpeaker();
    // A reply still being written is stopped too: what it said so far is kept, and the
    // owner's next words can be sent straight away.
    if (awaiting.current) opts.current.stopReply();
    awaiting.current = null;
    listen();
  }, [listen, silenceSpeaker]);

  const finishTurn = useCallback(async (event: Extract<SegmentEvent, { type: "end" }>) => {
    const mine = session.current;
    const id = ++utterance.current;
    const seg = segmenter.current;
    if (seg) seg.mode = "mute";
    move("transcribing");
    const controller = new AbortController(); transcribing.current = controller;
    const current = opts.current;
    let text = "";
    try {
      text = await transcribeAudio(encodeWav(event.audio, LIVE_RATE), current.settings?.language ?? null, controller.signal, [current.vocabulary, lastSpoken.current].filter(Boolean).join(" "));
    } catch (failure) {
      if (controller.signal.aborted || mine !== session.current) return;
      if (failure instanceof ApiError && failure.details.fallback === "browser") { end("unavailable"); return; }
      setNotice(failure instanceof Error ? failure.message : "Couldn't write that down. Say it again.");
      listen(); return;
    } finally { if (transcribing.current === controller) transcribing.current = null; }
    if (controller.signal.aborted || mine !== session.current || id !== utterance.current) return;
    setPartial(text);
    if (!text) { setNotice("Didn't catch that. Say it again."); listen(); return; }
    setNotice("");
    const command = liveCommand(text);
    if (command === "stop") { end("owner"); return; }
    if (command) {
      let handled = false;
      try { handled = !!current.onCommand && await current.onCommand(command); } catch { handled = false; }
      if (mine !== session.current || id !== utterance.current) return;
      if (handled) { if (phaseRef.current === "transcribing") listen(); return; }
      const reply = current.latestReply;
      if (command.startsWith("repeat") && reply?.text) { say(reply.text); return; }
    }
    awaiting.current = { before: current.latestReply?.key ?? null, key: null };
    if (seg) seg.mode = listenMode();
    move("thinking");
    // Speaking time: the clip less its 400 ms lead-in and the closing pause, never less than
    // the voiced time.
    const clipMs = (event.audio.length / LIVE_RATE) * 1000;
    const seconds = Math.max(event.speechMs, clipMs - 400 - pauseFor(current)) / 1000;
    const sent = await current.send(text, seconds);
    if (mine !== session.current || id !== utterance.current) return;
    if (!sent) { awaiting.current = null; opts.current.onUnsent?.(text); end("unsent"); }
  }, [end, listen, move, say]);

  const onSegment = useCallback((event: SegmentEvent) => {
    switch (event.type) {
      case "start":
        lastActivity.current = performance.now(); partialAt.current = performance.now();
        setPartial(""); setIdleLeft(null); move("hearing"); break;
      case "discard": listen(); break;
      case "barge": interrupt(); break;
      case "end": void finishTurn(event); break;
    }
  }, [finishTurn, interrupt, listen, move]);
  const segmentHandler = useRef(onSegment); segmentHandler.current = onSegment;

  const start = useCallback(async () => {
    const current = opts.current;
    if (phaseRef.current !== "off" || !current.available || !current.active || current.closed || !current.settings) return;
    const mine = ++session.current;
    setError(null); setNotice(""); setPartial(""); browserVoice.current = false;
    move("starting");
    try {
      // Both made inside the tap, so the browser lets later audio play without one.
      context.current = newAudioContext();
      audio.current = unlockedAudio();
      segmenter.current = new Segmenter({ sampleRate: LIVE_RATE, pauseMs: pauseFor(current) });
      const opened = await openMicrophone(context.current, (frame) => {
        const seg = segmenter.current;
        if (!seg || mine !== session.current) return;
        for (const event of seg.push(frame)) segmentHandler.current(event);
      });
      if (mine !== session.current) { opened.stop(); return; }
      mic.current = opened;
      listen();
    } catch (failure) {
      if (mine !== session.current) return;
      end("error", failure instanceof DOMException && (failure.name === "NotAllowedError" || failure.name === "SecurityError")
        ? "Live voice needs the microphone. Allow it in the browser's site settings, then try again."
        : "No microphone could be opened. Connect one and try again.");
    }
  }, [end, listen, move]);

  /** Send what has been said so far without waiting for the pause. */
  const sendNow = useCallback(() => {
    const event = segmenter.current?.flush();
    if (event) segmentHandler.current(event);
  }, []);

  /** Send directly typed or dictated text as a spoken turn. */
  const activity = useCallback(() => { lastActivity.current = performance.now(); setIdleLeft(null); }, []);
  const sendText = useCallback(async (text: string): Promise<boolean> => {
    const trimmed = text.trim();
    if (phaseRef.current === "off" || !trimmed || textSending.current !== null) return false;
    const mine = session.current;
    const id = ++utterance.current;
    textSending.current = id;
    const stopping = !!awaiting.current;
    awaiting.current = null;
    silenceSpeaker();
    transcribing.current?.abort(); transcribing.current = null;
    segmenter.current?.reset();
    if (segmenter.current) segmenter.current.mode = "mute";
    move("thinking"); setPartial("");
    try {
      if (stopping && !await opts.current.stopReply()) {
        if (mine === session.current) end("unsent", "Couldn’t confirm the reply stopped. Your live text draft is kept.");
        return false;
      }
      if (mine !== session.current || id !== utterance.current) return false;
      awaiting.current = { before: opts.current.latestReply?.key ?? null, key: null };
      if (segmenter.current) segmenter.current.mode = listenMode();
      const sent = await opts.current.send(trimmed, undefined);
      if (mine !== session.current || id !== utterance.current) return sent;
      if (!sent) { awaiting.current = null; end("unsent", "Live voice paused because that message wasn't sent. Your live text draft is kept."); }
      return sent;
    } catch {
      if (mine === session.current && id === utterance.current) { awaiting.current = null; end("unsent", "Couldn't confirm that message was sent. Your live text draft is kept; check the message notice before retrying."); }
      return false;
    } finally { if (textSending.current === id) textSending.current = null; }
  }, [end, move, silenceSpeaker]);

  // The reply this loop waits for: speak it as it is written, then listen again.
  const reply = options.latestReply;
  useEffect(() => {
    const waiting = awaiting.current;
    if (!waiting || phaseRef.current === "off" || !reply) return;
    if (waiting.key === null) {
      if (reply.key === waiting.before) return;
      waiting.key = reply.key;
    } else if (waiting.key !== reply.key) return;
    if (reply.done && !reply.text.trim()) { awaiting.current = null; listen(); return; }
    speak(reply.text, reply.done, () => { awaiting.current = null; listen(); });
  }, [reply?.key, reply?.text, reply?.done, listen, speak]);

  // Ticks: the level meter, live words while talking, and the quiet that ends live mode.
  useEffect(() => {
    if (phase === "off" || phase === "starting") return;
    const mine = session.current;
    const tick = window.setInterval(() => {
      const seg = segmenter.current;
      if (!seg || mine !== session.current) return;
      setLevel(seg.level);
      const now = performance.now();
      if (phaseRef.current === "listening") {
        const left = idleFor(opts.current) - (now - lastActivity.current);
        if (left <= 0) { end("idle"); return; }
        setIdleLeft(left <= IDLE_WARNING_MS ? Math.ceil(left / 1000) : null);
      } else setIdleLeft(null);
      const quiet = seg.silence;
      const early = !opts.current.interview && quiet >= EARLY_END_MS && checkedQuiet.current !== utterance.current;
      if (phaseRef.current === "hearing" && !partialBusy.current && (early || now - partialAt.current >= PARTIAL_EVERY_MS)) {
        const heard = seg.snapshot();
        if (!heard || heard.length > PARTIAL_MAX_SECONDS * LIVE_RATE) return;
        partialAt.current = now; partialBusy.current = true;
        if (early) checkedQuiet.current = utterance.current;
        const id = utterance.current;
        transcribeAudio(encodeWav(heard, LIVE_RATE), opts.current.settings?.language ?? null, undefined, opts.current.vocabulary)
          .then((text) => {
            if (mine !== session.current || id !== utterance.current || phaseRef.current !== "hearing") return;
            setPartial(text);
            // Still quiet and the sentence is finished: end the turn now.
            if (early && segmenter.current && segmenter.current.silence >= EARLY_END_MS && looksComplete(text)) sendNow();
          })
          .catch(() => undefined)
          .finally(() => { partialBusy.current = false; });
      }
      if (quiet === 0 && checkedQuiet.current === utterance.current) checkedQuiet.current = -1;
    }, 120);
    return () => window.clearInterval(tick);
  }, [phase, end, sendNow]);

  // Settings can change while live (the pause length).
  useEffect(() => { if (segmenter.current && options.settings) segmenter.current.pauseMs = pauseFor(options); }, [options.settings?.live_pause_ms, options.interview]);
  useEffect(() => { if (!options.active) end("hidden"); }, [options.active, end]);
  useEffect(() => { if (options.closed) end("closed", options.closed); }, [options.closed, end]);
  useEffect(() => { if (!options.available) end("unavailable"); }, [options.available, end]);
  useEffect(() => {
    const visibility = () => { if (document.visibilityState === "hidden") end("hidden"); };
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, [end]);
  useEffect(() => () => {
    session.current++;
    transcribing.current?.abort();
    speaker.current?.controller.abort(); audio.current?.pause();
    mic.current?.stop(); void context.current?.close().catch(() => undefined);
  }, []);

  return {
    phase, live: phase !== "off", partial, level, idleLeft, error, notice,
    start, end: () => end("owner"), interrupt, sendNow, sendText, activity, say,
    clearError: () => setError(null), clearNotice: () => setNotice(""),
  };
}

export type LiveVoice = ReturnType<typeof useLiveVoice>;

// Interviews get a longer pause before a turn ends: thinking aloud has gaps.
function pauseFor(options: LiveVoiceOptions) {
  const pause = options.settings?.live_pause_ms ?? 1400;
  return options.interview ? Math.max(pause, 2200) : pause;
}
function idleFor(options: LiveVoiceOptions) {
  const settings = options.settings;
  return 1000 * (options.interview ? settings?.live_interview_idle_seconds ?? 90 : settings?.live_idle_seconds ?? 35);
}
