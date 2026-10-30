// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CommunicationRehearsal } from "./CommunicationRehearsal";

vi.mock("../conversation/ConversationView", () => ({ ConversationView: ({ onTurnState, closed }: { onTurnState: (running: boolean) => void; closed?: string }) => <div><button onClick={() => onTurnState(true)}>Begin held counterpart reply</button>{closed && <p>{closed}</p>}</div> }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it.each([ ["Pause rehearsal", "state", "paused"], ["End rehearsal now", "state", "ended"], ["Finish and look back", "finish", "finished"] ])("%s uses the accepted turn revision without waiting for the reply", async (label, route, state) => {
  const user = userEvent.setup(); let revision = 1; const posts: { url: string; body: Record<string, unknown> }[] = [];
  const item = () => ({ id: "rehearsal", thread_id: "thread", workspace_id: "personal", revision, completed_turns: 0, state: "active", situation: "Ask for time", desired_behavior: "Speak clearly", counterpart_role: "Colleague", intensity: "gentle", support_mode: "listen", simulation: true, debrief: null });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init) => { if (init.method === "GET") return Response.json(item()); const body = JSON.parse(init.body); posts.push({ url, body }); if (body.expected_revision !== revision) return Response.json({ code: "stale_revision", message: "This rehearsal changed." }, { status: 409 }); return Response.json({ ...item(), revision: revision + 1, state }); }));
  render(<CommunicationRehearsal id="rehearsal" providerMode="demo" />);
  await screen.findByRole("button", { name: "Begin held counterpart reply" });
  revision = 2; // Turn creation committed; its streamed reply is deliberately still running.
  await user.click(screen.getByRole("button", { name: "Begin held counterpart reply" }));
  await user.click(screen.getByRole("button", { name: label }));
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0].url).toBe(`/api/v1/me/rehearsals/rehearsal/${route}`);
  expect(posts[0].body.expected_revision).toBe(2);
  expect(await screen.findByText(/transcript is saved/i)).toBeTruthy();
});
