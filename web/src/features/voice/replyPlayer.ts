import { nextPiece } from "./speakAsWritten";
export type ReadingPhase = "loading" | "playing" | "paused" | "waiting";
interface Clip { text: string; sound: Blob | null }
interface PlayerOptions {
  audio?: HTMLAudioElement;
  speed: number;
  language: string;
  synthesize: (text: string, signal: AbortSignal) => Promise<Blob | null>;
  state: (phase: ReadingPhase | null) => void;
  error: (error: unknown) => void;
}
const aborted = () => new DOMException("Reading stopped", "AbortError");

/** One ordered stream, with one clip ahead and no synthesis bursts. */
export class ReplyPlayer {
  private controller = new AbortController();
  private text = "";
  private offset = 0;
  private done = false;
  private pumping = false;
  private paused = false;
  private audio: HTMLAudioElement | null = null;
  private utterance: SpeechSynthesisUtterance | null = null;
  private pending: Promise<Clip | null> | null = null;
  private wake: (() => void) | null = null;
  constructor(private options: PlayerOptions) {}
  get stopped() { return this.controller.signal.aborted; }
  update(text: string, done: boolean) {
    if (this.stopped) return;
    if (this.offset && text.slice(0, this.offset) !== this.text.slice(0, this.offset)) {
      this.fail(new Error("The reply changed while being read. Choose Read aloud to hear the updated reply.")); return;
    }
    this.text = text; this.done = done;
    if (this.pumping && this.audio && !this.paused && !this.pending) this.pending = this.take();
    if (!this.pumping) void this.pump();
  }
  stop() {
    this.controller.abort(); this.audio?.pause();
    if (this.utterance) window.speechSynthesis?.cancel();
    this.wake?.(); this.options.state(null);
  }
  pause() {
    if (this.stopped) return;
    this.paused = true; this.audio?.pause();
    if (this.utterance) window.speechSynthesis?.pause?.();
    this.options.state("paused");
  }
  resume() {
    if (this.stopped || !this.paused) return;
    this.paused = false;
    if (this.audio && !this.pending) this.pending = this.take();
    if (this.audio) void this.audio.play().then(() => { if (!this.paused && !this.stopped) this.options.state("playing"); }, error => this.fail(error));
    if (this.utterance) { window.speechSynthesis?.resume?.(); this.options.state("playing"); }
    this.wake?.(); this.wake = null;
    if (!this.pumping) void this.pump();
  }
  setSpeed(speed: number) {
    this.options.speed = speed;
    if (this.audio) this.audio.playbackRate = speed;
    // Browser speech has no portable mid-utterance rate control. The next sentence uses it.
  }
  private fail(error: unknown) { if (!this.stopped) { this.options.error(error); this.stop(); } }
  private async unpaused() {
    if (this.paused && !this.stopped) await new Promise<void>(resolve => { this.wake = resolve; });
    if (this.stopped) throw aborted();
  }
  private take(): Promise<Clip | null> | null {
    while (this.offset < this.text.length) {
      const piece = nextPiece(this.text, this.offset, this.done, true);
      if (piece.next <= this.offset) return null;
      this.offset = piece.next;
      if (piece.speech) {
        // Observe errors immediately, even if playback is paused or the current clip fails.
        return this.options.synthesize(piece.speech, this.controller.signal)
          .then(sound => ({ text: piece.speech, sound }), error => { this.fail(error); return null; });
      }
    }
    return null;
  }
  private async pump() {
    this.pumping = true;
    try {
      while (!this.stopped) {
        await this.unpaused();
        const next = this.pending ?? this.take(); this.pending = null;
        if (!next) break;
        this.options.state("loading");
        const clip = await next;
        await this.unpaused();
        if (!clip) break;
        this.pending = this.take();
        await this.play(clip);
      }
      if (!this.stopped) {
        if (this.done && this.offset >= this.text.length) this.options.state(null);
        else this.options.state(this.paused ? "paused" : "waiting");
      }
    } catch (error) { this.fail(error); }
    finally { this.pumping = false; }
  }
  private play(clip: Clip) {
    const signal = this.controller.signal;
    return new Promise<void>((resolve, reject) => {
      let url: string | null = null;
      let settled = false;
      const clean = () => {
        if (settled) return false;
        settled = true;
        signal.removeEventListener("abort", cancel);
        if (this.audio) { this.audio.onended = null; this.audio.onerror = null; }
        if (this.utterance) { this.utterance.onend = null; this.utterance.onerror = null; }
        this.audio = null; this.utterance = null;
        if (url) URL.revokeObjectURL(url);
        return true;
      };
      const cancel = () => { const element = this.audio; const spoken = this.utterance; clean(); element?.pause(); if (spoken) window.speechSynthesis?.cancel(); reject(aborted()); };
      const ended = () => { if (clean()) resolve(); };
      const failed = (message: string) => { if (clean()) reject(new Error(message)); };
      signal.addEventListener("abort", cancel, { once: true });
      if (signal.aborted) { cancel(); return; }
      if (clip.sound) {
        url = URL.createObjectURL(clip.sound);
        const element = this.options.audio ?? new Audio(url); element.src = url; this.audio = element;
        element.playbackRate = this.options.speed; element.preservesPitch = true;
        element.onended = ended;
        element.onerror = () => failed("The audio could not be played. Choose Read aloud to try again.");
        void element.play().then(() => {
          if (settled) return;
          if (this.paused) element.pause();
          else if (!signal.aborted) this.options.state("playing");
        }, () => failed("Your browser blocked audio. Choose Read aloud to try again."));
      } else {
        if (typeof window.speechSynthesis?.speak !== "function" || typeof window.SpeechSynthesisUtterance !== "function") {
          failed("Read-aloud is unavailable in this browser. Configure local speech in Voice settings."); return;
        }
        const spoken = new SpeechSynthesisUtterance(clip.text); this.utterance = spoken;
        spoken.rate = this.options.speed; spoken.lang = this.options.language;
        spoken.onend = ended; spoken.onerror = () => failed("Browser read-aloud stopped. Choose Read aloud to try again.");
        window.speechSynthesis.speak(spoken); this.options.state("playing");
      }
    });
  }
}
