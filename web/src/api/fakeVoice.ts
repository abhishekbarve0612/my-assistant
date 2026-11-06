import { LIVE_DEFAULTS, type VoicePreferences, type VoiceStatus } from "./voice";

/** Isolated fixtures for voice controls; live audio always comes from the actual backend. */
export class FakeVoice {
  settings: VoicePreferences = { enabled: false, voice: null, speed: 1, auto_read: false, language: null, ...LIVE_DEFAULTS };
  server: VoiceStatus["server"] = { configured: false, reachable: false, voices: [], fallback: "browser" };
  transcript = "An example spoken draft";
  route(method: string, path: string, body: Record<string, unknown> | null): Response | null {
    if (method === "GET" && path === "/voice") return Response.json({ server: { ...this.server, cache_key: "fake-speech-v1" }, settings: this.settings });
    if (method === "PUT" && path === "/settings/voice") {
      this.settings = { ...this.settings, ...body } as VoicePreferences;
      return Response.json(this.settings);
    }
    if (method === "POST" && path === "/voice/transcribe") return Response.json({ text: this.transcript });
    if (method === "POST" && path === "/voice/speak") return this.server.reachable
      // A string body: Node's Response cannot read a jsdom Blob on every Node version.
      ? new Response("illustrative audio", { headers: { "Content-Type": "audio/mpeg" } })
      : Response.json({ code: "voice_not_configured", message: "Use browser read-aloud in this preview.", details: { fallback: "browser" } }, { status: 409 });
    return null;
  }
}
