/**
 * Live voice mode's ears: finds where the owner starts and stops talking in a stream of
 * microphone frames, with no model involved. Pure logic, so it is tested without audio.
 *
 * Loudness is compared with a noise floor learned from the room, so a fan or traffic doesn't
 * count as speech. A short pre-roll keeps the first syllable that crossed the threshold.
 */
export type ListenMode = "listen" | "barge" | "mute";
export type SegmentEvent =
  | { type: "start" }
  | { type: "end"; audio: Float32Array; speechMs: number }
  | { type: "discard" }
  | { type: "barge" };

export interface SegmenterOptions {
  sampleRate: number;
  /** Quiet after speech that ends the owner's turn. */
  pauseMs: number;
  /** Less voiced audio than this is a cough or a click, not a turn. */
  minSpeechMs?: number;
  preRollMs?: number;
  /** A turn this long is sent even without a pause. */
  maxUtteranceMs?: number;
}

const ONSET_MS = 120;
// Speaking over a reply must be louder and longer than starting a turn: the reply's own
// sound can leak into the microphone.
const BARGE_MS = 280;
const MIN_LEVEL = 0.012;
const MIN_BARGE_LEVEL = 0.035;

export function rms(frame: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < frame.length; i++) sum += frame[i] * frame[i];
  return frame.length ? Math.sqrt(sum / frame.length) : 0;
}

export class Segmenter {
  mode: ListenMode = "listen";
  /** The latest loudness, 0..1, for the level meter. */
  level = 0;
  private floor = 0.004;
  private preRoll: Float32Array[] = [];
  private preRollSamples = 0;
  private utterance: Float32Array[] | null = null;
  private utteranceSamples = 0;
  private voicedMs = 0;
  private quietMs = 0;
  private loudMs = 0;
  private readonly options: Required<SegmenterOptions>;

  constructor(options: SegmenterOptions) {
    this.options = { minSpeechMs: 300, preRollMs: 400, maxUtteranceMs: 90_000, ...options };
  }

  get hearing() { return this.utterance !== null; }
  /** How long it has been quiet in the turn being heard, in ms. */
  get silence() { return this.utterance ? this.quietMs : 0; }
  set pauseMs(value: number) { this.options.pauseMs = value; }

  /** Feed one frame of mono samples; returns what happened. */
  push(frame: Float32Array): SegmentEvent[] {
    const ms = (frame.length / this.options.sampleRate) * 1000;
    const level = rms(frame);
    this.level = Math.min(1, level * 8);
    if (this.mode === "mute") { this.loudMs = 0; return []; }
    if (this.mode === "barge") {
      // Keep the latest audio, so words spoken over the reply aren't lost when listening resumes.
      this.keepPreRoll(frame);
      const loud = level > Math.max(this.floor * 6, MIN_BARGE_LEVEL);
      this.loudMs = loud ? this.loudMs + ms : 0;
      if (this.loudMs >= BARGE_MS) { this.loudMs = 0; return [{ type: "barge" }]; }
      return [];
    }
    const speech = level > Math.max(this.floor * 3, MIN_LEVEL);
    if (!this.utterance) {
      // Learn the room's noise while nobody is talking; rise slowly, fall quickly.
      if (!speech) this.floor = level < this.floor ? this.floor * 0.8 + level * 0.2 : this.floor * 0.98 + level * 0.02;
      this.keepPreRoll(frame);
      this.loudMs = speech ? this.loudMs + ms : 0;
      if (this.loudMs < ONSET_MS) return [];
      this.utterance = [...this.preRoll];
      this.utteranceSamples = this.preRollSamples;
      this.voicedMs = this.loudMs; this.quietMs = 0; this.loudMs = 0;
      this.preRoll = []; this.preRollSamples = 0;
      return [{ type: "start" }];
    }
    this.utterance.push(frame);
    this.utteranceSamples += frame.length;
    if (speech) { this.voicedMs += ms; this.quietMs = 0; } else this.quietMs += ms;
    const lengthMs = (this.utteranceSamples / this.options.sampleRate) * 1000;
    if (this.quietMs >= this.options.pauseMs || lengthMs >= this.options.maxUtteranceMs) return [this.finish()];
    return [];
  }

  /** End the current turn now (the owner pressed Send now). */
  flush(): SegmentEvent | null {
    return this.utterance ? this.finish() : null;
  }

  /** The audio heard so far in this turn, for a live preview of the words. */
  snapshot(): Float32Array | null {
    return this.utterance ? join(this.utterance, this.utteranceSamples) : null;
  }

  /** Forget the turn in progress; with `keepPreRoll`, the latest audio stays as its start. */
  reset(keepPreRoll = false) {
    this.utterance = null; this.utteranceSamples = 0;
    if (!keepPreRoll) { this.preRoll = []; this.preRollSamples = 0; }
    this.voicedMs = 0; this.quietMs = 0; this.loudMs = 0;
  }

  private finish(): SegmentEvent {
    const audio = join(this.utterance!, this.utteranceSamples);
    const speechMs = this.voicedMs;
    this.reset();
    return speechMs >= this.options.minSpeechMs ? { type: "end", audio, speechMs } : { type: "discard" };
  }

  private keepPreRoll(frame: Float32Array) {
    this.preRoll.push(frame); this.preRollSamples += frame.length;
    const limit = (this.options.preRollMs / 1000) * this.options.sampleRate;
    while (this.preRoll.length > 1 && this.preRollSamples - this.preRoll[0].length >= limit) {
      this.preRollSamples -= this.preRoll.shift()!.length;
    }
  }
}

// Words a sentence doesn't end on: a pause after them is a breath, not the end of a turn.
const TRAILING = new Set(`and but or so because then the a an to of with like um uh er hmm
  if when which that is are was my your for in on at about matlab aur ki ke ka toh ya`.split(/\s+/));

/**
 * Whether a live transcript reads as a finished thought: at least three words, ending on
 * sentence punctuation, and not on a word that leads somewhere ("and", "because", "um").
 * Used to end a turn after a short pause instead of the full one (whole-app plan R9).
 */
export function looksComplete(text: string): boolean {
  const trimmed = text.trim();
  if (trimmed.split(/\s+/).length < 3 || /(\.\.\.|…|,)$/.test(trimmed) || !/[.?!]$/.test(trimmed)) return false;
  const last = trimmed.replace(/[.?!]+$/, "").split(/\s+/).pop()!.toLowerCase().replace(/[^\p{L}']/gu, "");
  return !TRAILING.has(last);
}

function join(frames: Float32Array[], total: number): Float32Array {
  const out = new Float32Array(total);
  let at = 0;
  for (const frame of frames) { out.set(frame, at); at += frame.length; }
  return out;
}

/** Average down to `to` Hz; speech-to-text wants 16 kHz and anything more is wasted upload. */
export function downsample(input: Float32Array, from: number, to = 16_000): Float32Array {
  if (from <= to) return input;
  const ratio = from / to;
  const out = new Float32Array(Math.floor(input.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio), end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j];
    out[i] = end > start ? sum / (end - start) : 0;
  }
  return out;
}

/** 16-bit mono PCM WAV: every speech server reads it, and it needs no encoder. */
export function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const text = (at: number, value: string) => { for (let i = 0; i < value.length; i++) view.setUint8(at + i, value.charCodeAt(i)); };
  text(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); text(8, "WAVE");
  text(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}
