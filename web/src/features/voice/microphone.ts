import { downsample } from "./segmenter";

export const LIVE_RATE = 16_000;
export interface Microphone { stop(): void }
type AudioContextClass = typeof AudioContext;

export const liveSupported = () => typeof navigator.mediaDevices?.getUserMedia === "function"
  && typeof (window.AudioContext ?? (window as unknown as { webkitAudioContext?: AudioContextClass }).webkitAudioContext) === "function";

/** Created in the tap that starts live mode: browsers only let audio start from a gesture. */
export function newAudioContext(): AudioContext {
  const Context = window.AudioContext ?? (window as unknown as { webkitAudioContext: AudioContextClass }).webkitAudioContext;
  return new Context();
}

/**
 * The microphone as 16 kHz mono frames. Echo cancellation keeps most of the reply's own
 * sound out, so speaking over a reply can interrupt it.
 */
export async function openMicrophone(context: AudioContext, onFrame: (frame: Float32Array) => void): Promise<Microphone> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  if (context.state === "suspended") await context.resume().catch(() => undefined);
  const source = context.createMediaStreamSource(stream);
  // ScriptProcessor is old but works in every browser this app supports, iPhone Safari included,
  // without a separate worklet file.
  const processor = context.createScriptProcessor(2048, 1, 1);
  const silent = context.createGain();
  silent.gain.value = 0;
  processor.onaudioprocess = (event) => onFrame(downsample(new Float32Array(event.inputBuffer.getChannelData(0)), context.sampleRate, LIVE_RATE));
  source.connect(processor); processor.connect(silent); silent.connect(context.destination);
  return {
    stop() {
      processor.onaudioprocess = null;
      try { source.disconnect(); processor.disconnect(); silent.disconnect(); } catch { /* Already disconnected. */ }
      stream.getTracks().forEach((track) => track.stop());
    },
  };
}

// A tenth of a second of silence, played in the starting tap so later replies may play.
const SILENCE = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
export function unlockedAudio(): HTMLAudioElement {
  const audio = new Audio();
  audio.src = SILENCE;
  void audio.play()?.catch(() => undefined);
  return audio;
}
