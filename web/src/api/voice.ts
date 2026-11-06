import { request, UNAUTHENTICATED } from "./client";
import { speechAudioCache } from "../features/voice/audioCache";
import { ApiError } from "./errors";

export interface VoicePreferences {
  enabled: boolean; voice: string | null; speed: number; auto_read: boolean; language: string | null;
  /** Live voice mode: the pause that ends a spoken turn, the quiet that ends live mode, speaking over a reply, and rich vs conversational mode. */
  live_pause_ms: number; live_idle_seconds: number; live_interview_idle_seconds: number; live_interrupt: boolean; live_mode: "rich" | "conversational";
}
export const LIVE_DEFAULTS = { live_pause_ms: 1400, live_idle_seconds: 35, live_interview_idle_seconds: 90, live_interrupt: true, live_mode: "rich" } as const;
const whole = (value: unknown, min: number, max: number) => typeof value === "number" && Number.isInteger(value) && value >= min && value <= max;
export interface VoiceStatus { server: { cache_key?: string; configured: boolean; reachable: boolean; voices: { id: string; label: string }[]; fallback: "browser" | null }; settings: VoicePreferences }
const record = (value: unknown): Record<string, unknown> | null => value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
function invalid(): never { throw new ApiError({ code: "voice_contract", message: "The voice response could not be read. Reload voice settings and try again." }); }
function preferences(value: unknown): VoicePreferences {
  const data = record(value);
  if (!data || typeof data.enabled !== "boolean" || typeof data.auto_read !== "boolean" || typeof data.speed !== "number" || !Number.isFinite(data.speed) || data.speed < .5 || data.speed > 2
    || !(data.voice === null || typeof data.voice === "string") || !(data.language === null || typeof data.language === "string")) return invalid();
  // A server from before live voice mode has no live settings: use the defaults.
  const live = { ...LIVE_DEFAULTS, ...Object.fromEntries(Object.keys(LIVE_DEFAULTS).filter((key) => key in data).map((key) => [key, data[key]])) };
  if (!whole(live.live_pause_ms, 600, 5000) || !whole(live.live_idle_seconds, 10, 600) || !whole(live.live_interview_idle_seconds, 10, 900) || typeof live.live_interrupt !== "boolean" || (live.live_mode !== "rich" && live.live_mode !== "conversational")) return invalid();
  return { enabled: data.enabled, voice: data.voice as string | null, speed: data.speed, auto_read: data.auto_read, language: data.language as string | null,
    live_pause_ms: live.live_pause_ms, live_idle_seconds: live.live_idle_seconds, live_interview_idle_seconds: live.live_interview_idle_seconds, live_interrupt: live.live_interrupt, live_mode: live.live_mode };
}
export async function getVoiceStatus(signal?: AbortSignal): Promise<VoiceStatus> {
  const data = record(await request<unknown>("GET", "/voice", undefined, signal));
  const server = record(data?.server);
  if (!server || typeof server.configured !== "boolean" || typeof server.reachable !== "boolean" || !Array.isArray(server.voices) || !(server.fallback === null || server.fallback === "browser")) return invalid();
  const voices = server.voices.map((entry) => {
    const voice = record(entry);
    if (!voice || typeof voice.id !== "string" || !voice.id.trim() || typeof voice.label !== "string") return invalid();
    return { id: voice.id, label: voice.label };
  });
  return { server: { cache_key: typeof server.cache_key === "string" ? server.cache_key : undefined, configured: server.configured, reachable: server.reachable, fallback: server.fallback as "browser" | null, voices }, settings: preferences(data?.settings) };
}
export async function saveVoiceSettings(patch: Partial<VoicePreferences>, signal?: AbortSignal): Promise<VoicePreferences> {
  return preferences(await request<unknown>("PUT", "/settings/voice", patch, signal));
}

/** Audio routes use binary/multipart bodies and are never retried automatically. */
async function audioRequest(path: string, body: BodyInit, json: boolean, signal?: AbortSignal): Promise<Response> {
  let response: Response;
  try { response = await fetch(`/api/v1/voice/${path}`, { method: "POST", body, credentials: "same-origin", signal, headers: { "X-Assistant-Request": "1", ...(json ? { "Content-Type": "application/json" } : {}) } }); }
  catch (error) { if (signal?.aborted) throw error; throw new ApiError({ code: "offline", message: "Can't reach the speech service. Your draft is kept." }); }
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event(UNAUTHENTICATED));
    let data: Record<string, unknown> | null = null;
    try { data = record(await response.json()); } catch { /* Preserve an actionable generic error. */ }
    throw new ApiError({ code: typeof data?.code === "string" ? data.code : "voice_failed", message: typeof data?.message === "string" ? data.message : "The speech request failed. Try again.", details: record(data?.details) ?? {} }, response.status);
  }
  return response;
}
export async function speakReply(text: string, settings: VoicePreferences, signal?: AbortSignal): Promise<Blob> {
  const response = await audioRequest("speak", JSON.stringify({ text, voice: settings.voice, speed: settings.speed, format: "mp3" }), true, signal);
  const audio = await response.blob();
  if (!audio.size || !audio.type.startsWith("audio/")) throw new ApiError({ code: "voice_failed", message: "The speech service did not return playable audio." });
  return audio;
}
/** `prompt` lists words the speech may contain, for servers that take a vocabulary hint. */
export async function transcribeAudio(audio: Blob, language: string | null, signal?: AbortSignal, prompt?: string): Promise<string> {
  if (!audio.size || audio.size > 25 * 1024 * 1024) throw new ApiError({ code: "too_large", message: "Record a shorter message, up to 25 MB." });
  const form = new FormData();
  const extension = audio.type.includes("mp4") ? "mp4" : audio.type.includes("ogg") ? "ogg" : audio.type.includes("wav") ? "wav" : "webm";
  form.append("audio", audio, `speech.${extension}`);
  if (language) form.append("language", language);
  if (prompt?.trim()) form.append("prompt", prompt.trim().slice(-600));
  const data = record(await (await audioRequest("transcribe", form, false, signal)).json());
  if (!data || typeof data.text !== "string") return invalid();
  return data.text.trim();
}

/** Synthesize at base speed: playback rate is controlled locally, so speed changes reuse audio. */
export function cachedReplyAudio(text: string, settings: VoicePreferences, server: VoiceStatus["server"], signal: AbortSignal): Promise<Blob> {
  const make = (owned: AbortSignal) => speakReply(text, { ...settings, speed: 1 }, owned);
  // Older backends cannot identify default voice/model changes safely; don't cache across calls.
  if (!server.cache_key) return make(signal);
  return speechAudioCache.get(JSON.stringify([server.cache_key, settings.voice, "mp3", text]), make, signal);
}
