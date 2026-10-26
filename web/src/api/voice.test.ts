import { afterEach, expect, it, vi } from "vitest";
import { LIVE_DEFAULTS, getVoiceStatus, saveVoiceSettings, speakReply, transcribeAudio } from "./voice";

afterEach(() => vi.unstubAllGlobals());
// An older server's settings, without live voice mode's: the defaults fill them in.
const settings = { enabled: false, voice: null, speed: 1, auto_read: false, language: null };
const full = { ...settings, ...LIVE_DEFAULTS };
it("reads the documented voice server and settings", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ server: { configured: false, reachable: false, voices: [], fallback: "browser" }, settings })));
  expect(await getVoiceStatus()).toMatchObject({ settings, server: { fallback: "browser" } });
});
it("saves voice fields without changing model settings", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ ...settings, enabled: true, speed: 1.2 }));
  vi.stubGlobal("fetch", fetcher);
  await saveVoiceSettings({ enabled: true, speed: 1.2 });
  expect(fetcher).toHaveBeenCalledWith("/api/v1/settings/voice", expect.objectContaining({ method: "PUT", body: JSON.stringify({ enabled: true, speed: 1.2 }) }));
});
it("reads audio as a blob with the mutation header", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response("MP3", { headers: { "Content-Type": "audio/mpeg" } }));
  vi.stubGlobal("fetch", fetcher);
  expect((await speakReply("A reply", full)).type).toBe("audio/mpeg");
  expect(fetcher).toHaveBeenCalledWith("/api/v1/voice/speak", expect.objectContaining({ credentials: "same-origin", headers: expect.objectContaining({ "X-Assistant-Request": "1" }) }));
});
it("uploads one recording as multipart and returns its transcript", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ text: "A spoken draft" }));
  vi.stubGlobal("fetch", fetcher);
  expect(await transcribeAudio(new Blob(["recording"], { type: "audio/webm" }), "hi")).toBe("A spoken draft");
  const init = fetcher.mock.calls[0][1];
  expect(init.body.get("audio").name).toBe("speech.webm");
  expect(init.body.get("language")).toBe("hi");
  expect(init.headers["Content-Type"]).toBeUndefined();
  expect(fetcher).toHaveBeenCalledTimes(1);
});
it("keeps the server's explicit browser fallback on speech failures", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ code: "voice_unavailable", message: "Speech is stopped.", details: { fallback: "browser" } }, { status: 503 })));
  await expect(speakReply("Read", full)).rejects.toMatchObject({ code: "voice_unavailable", details: { fallback: "browser" } });
});
it("rejects malformed settings rather than enabling voice by default", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ server: {}, settings: { enabled: "yes" } })));
  await expect(getVoiceStatus()).rejects.toMatchObject({ code: "voice_contract" });
});
