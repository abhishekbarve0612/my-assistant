/** Turn event streams: server-sent events read from the backend's stored turn events.
 * Adapted from Chatty's api.ts. The reader never retries or resends on its own: after a
 * dropped connection the caller reconnects with the last sequence it saw. */

import { ApiError } from "./errors";

export interface TurnCost {
  status: "demo" | "exact" | "partial" | "unknown" | "unpriced";
  microusd: number | null;
}

interface Base<T extends string, P> {
  turn_id: string;
  /** Starts at 1 and increases by one per event within a turn. */
  seq: number;
  type: T;
  payload: P;
}

interface Ending {
  message_id: string | null;
  /** The full assistant text that was saved (partial for stopped and error). */
  text: string;
  cost: TurnCost;
  limited_by?: string | null;
  actions?: string[];
}

export type TurnEvent =
  | Base<"accepted", Record<string, never>>
  | Base<"text_delta", { text: string }>
  | Base<"tool_activity", { call_id: string; name: string; summary: string; state: "running" | "done" | "failed" }>
  | Base<"completed", Ending>
  | Base<"stopped", Ending>
  | Base<"error", Ending & { code: string; message: string; retryable: boolean }>;

export const TERMINAL_EVENTS: ReadonlySet<TurnEvent["type"]> = new Set(["completed", "stopped", "error"]);

export const isTerminal = (event: TurnEvent) => TERMINAL_EVENTS.has(event.type);

/** Parses server-sent events from arbitrary text chunks. */
export class SseParser {
  private buffer = "";

  push(chunk: string): TurnEvent[] {
    this.buffer = (this.buffer + chunk).replace(/\r\n/g, "\n");
    const events: TurnEvent[] = [];
    let boundary: number;
    while ((boundary = this.buffer.indexOf("\n\n")) !== -1) {
      const frame = this.buffer.slice(0, boundary);
      this.buffer = this.buffer.slice(boundary + 2);
      const data = frame
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).replace(/^ /, ""))
        .join("\n");
      if (data) events.push(JSON.parse(data) as TurnEvent);
    }
    return events;
  }
}

/** Yields a turn's events after `afterSeq`, ending after its terminal event. Throws
 * ApiError "stream_ended" if the connection closes first, so the caller can reconnect
 * from the last seq it received. */
export async function* streamTurnEvents(turnId: string, afterSeq: number, signal: AbortSignal): AsyncGenerator<TurnEvent> {
  const url = `/api/v1/turns/${encodeURIComponent(turnId)}/events?after_seq=${afterSeq}`;
  const response = await fetch(url, { headers: { Accept: "text/event-stream" }, signal });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(
      { code: body.code ?? "http_error", message: body.message ?? `Request failed (${response.status})`, retryable: body.retryable, details: body.details },
      response.status,
    );
  }
  if (!response.body) throw new ApiError({ code: "stream_ended", message: "The reply connection ended. Reconnect to check the conversation.", retryable: true });
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  let last = afterSeq;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const event of parser.push(decoder.decode(value, { stream: true }))) {
        if (event.seq <= last) continue; // never show an event twice
        last = event.seq;
        yield event;
        if (isTerminal(event)) return;
      }
    }
    throw new ApiError({
      code: "stream_ended",
      message: "The connection dropped before the reply finished. Reconnect to check what was saved.",
      retryable: true,
      details: { last_seq: last },
    });
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
