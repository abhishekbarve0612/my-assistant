import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./errors";
import { SseParser, streamTurnEvents, type TurnEvent } from "./stream";

const frame = (e: { seq: number; type: string }) => `id: ${e.seq}\nevent: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`;
const ev = (seq: number, type: string, payload: object = {}) => ({ turn_id: "t", seq, type, payload });
const ending = { message_id: "m", text: "hi", cost: { status: "demo", microusd: 0 } };

function body(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
}

describe("SseParser", () => {
  it("handles CRLF delimiters split between chunks", () => {
    const parser = new SseParser();
    expect(parser.push('data: {"type":"completed","turn_id":"t","seq":1}\r')).toEqual([]);
    expect(parser.push("\n\r")).toEqual([]);
    expect(parser.push("\n")).toEqual([{ type: "completed", turn_id: "t", seq: 1 }]);
  });

  it("reassembles events split at any byte, including inside emoji", () => {
    const text = frame(ev(1, "text_delta", { text: "こんにちは🙂" })) + frame(ev(2, "completed", ending));
    const bytes = new TextEncoder().encode(text);
    for (const size of [1, 3, 7]) {
      const parser = new SseParser();
      const decoder = new TextDecoder();
      const events: TurnEvent[] = [];
      for (let i = 0; i < bytes.length; i += size) {
        events.push(...parser.push(decoder.decode(bytes.slice(i, i + size), { stream: true })));
      }
      expect(events.map((e) => e.type)).toEqual(["text_delta", "completed"]);
      expect(events[0].payload).toEqual({ text: "こんにちは🙂" });
    }
  });
});

describe("streamTurnEvents", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("resumes after a sequence and stops at the terminal event", async () => {
    const fetch = vi.fn(async (_url: string) => body([frame(ev(4, "text_delta", { text: "!" })), frame(ev(5, "completed", ending))]));
    vi.stubGlobal("fetch", fetch);
    const events: TurnEvent[] = [];
    for await (const event of streamTurnEvents("t", 3, new AbortController().signal)) events.push(event);
    expect(events.map((e) => e.seq)).toEqual([4, 5]);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/turns/t/events?after_seq=3");
  });

  it("reports a truncated stream instead of silently completing, and never refetches", async () => {
    const fetch = vi.fn(async () => body([frame(ev(1, "accepted")), frame(ev(2, "text_delta", { text: "Hel" }))]));
    vi.stubGlobal("fetch", fetch);
    const events: TurnEvent[] = [];
    const error = await (async () => {
      try {
        for await (const event of streamTurnEvents("t", 0, new AbortController().signal)) events.push(event);
      } catch (e) {
        return e;
      }
    })();
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: "stream_ended", details: { last_seq: 2 } });
    expect(events.map((e) => e.type)).toEqual(["accepted", "text_delta"]);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("skips events at or before the requested sequence", async () => {
    vi.stubGlobal("fetch", async () => body([frame(ev(2, "text_delta", { text: "x" })), frame(ev(3, "stopped", ending))]));
    const seqs: number[] = [];
    for await (const event of streamTurnEvents("t", 2, new AbortController().signal)) seqs.push(event.seq);
    expect(seqs).toEqual([3]);
  });

  it("raises the backend's error shape for a missing turn", async () => {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ code: "not_found", message: "That turn was not found.", retryable: false, details: {} }), { status: 404 }));
    await expect(async () => {
      for await (const _ of streamTurnEvents("nope", 0, new AbortController().signal)) void _;
    }).rejects.toMatchObject({ code: "not_found", status: 404 });
  });
});
