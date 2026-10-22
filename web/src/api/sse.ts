/**
 * Temporary turn-event reader. Workstream A owns `api/stream.ts`; once it merges, its
 * `streamTurnEvents` replaces this file with the same signature and behaviour.
 */

import { TERMINAL_EVENTS, type TurnEvent } from "./contracts";
import { ApiError } from "./errors";

/**
 * Reads `GET /turns/{id}/events?after_seq=N` until a terminal event. Never retries by itself:
 * a connection that closes early throws `stream_ended`, and the caller reconnects with the last
 * sequence it saw.
 */
export async function* streamTurnEvents(turnId: string, afterSeq: number, signal: AbortSignal): AsyncGenerator<TurnEvent> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/turns/${encodeURIComponent(turnId)}/events?after_seq=${afterSeq}`, {
      headers: { Accept: "text/event-stream" },
      credentials: "same-origin",
      signal,
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw ended();
  }
  if (!response.ok || !response.body) {
    let body: { code?: string; message?: string } = {};
    try { body = await response.json(); } catch { /* not JSON */ }
    throw new ApiError({ code: body.code ?? "http_error", message: body.message ?? "Couldn't read the reply." }, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      let chunk: ReadableStreamReadResult<Uint8Array>;
      try { chunk = await reader.read(); } catch (error) {
        if (signal.aborted) throw error;
        throw ended();
      }
      if (chunk.done) throw ended();
      buffer += decoder.decode(chunk.value, { stream: true }).replace(/\r\n?/g, "\n");
      let boundary: number;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const data = frame.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trimStart()).join("\n");
        if (!data) continue;
        const event = JSON.parse(data) as TurnEvent;
        yield event;
        if (TERMINAL_EVENTS.has(event.type)) return;
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}

const ended = () => new ApiError({ code: "stream_ended", message: "The reply connection closed early.", retryable: true });
