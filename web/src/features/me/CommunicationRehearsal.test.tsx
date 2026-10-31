// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CommunicationRehearsal, RehearsalLauncher } from "./CommunicationRehearsal";
import { parseRoute } from "../../router";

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

it("requests feedback explicitly and keeps cancellation available while it is pending", async () => {
  const user = userEvent.setup(); const posts: string[] = [];
  let item = { id: "feedback", thread_id: "thread", workspace_id: "personal", revision: 3, completed_turns: 1, state: "finished", situation: "Ask for time", desired_behavior: "Speak clearly", counterpart_role: "Colleague", intensity: "gentle", support_mode: "listen", simulation: true, turns: [{ user_message_id: "owner" }], debrief: { status: "unavailable", reason: "No feedback requested.", quote: null, observation: null, alternative: null, experiment: null } };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init) => {
    if (init.method !== "GET") { posts.push(url); const body = JSON.parse(init.body); expect(body.expected_revision).toBe(item.revision); item = { ...item, revision: item.revision + 1, debrief: { ...item.debrief, status: url.endsWith("/cancel") ? "unavailable" : "pending", reason: url.endsWith("/cancel") ? "Feedback cancelled." : "Feedback pending." } }; }
    return Response.json(item);
  }));
  render(<CommunicationRehearsal id="feedback" providerMode="demo" />);
  await screen.findByRole("button", { name: "Request AI feedback on my words" });
  expect(posts).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Request AI feedback on my words" }));
  await screen.findByRole("button", { name: "Cancel AI feedback" });
  expect(posts).toEqual(["/api/v1/me/rehearsals/feedback/feedback"]);
  await user.click(screen.getByRole("button", { name: "Cancel AI feedback" }));
  await screen.findByText("Feedback cancelled.");
  expect(posts[1]).toBe("/api/v1/me/rehearsals/feedback/feedback/cancel");
});

it("opens a created rehearsal through the canonical Talk route", async () => {
  const user = userEvent.setup(); window.history.replaceState(null, "", "/me");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init) => Response.json(url.includes("capabilities") ? { personal: true } : init.method === "GET" ? { items: [] } : { id: "created" })));
  render(<RehearsalLauncher />);
  await user.click(await screen.findByText("Set up a short rehearsal"));
  await user.type(screen.getByLabelText("What situation would I like to practice?"), "Ask for time");
  await user.type(screen.getByLabelText("What would I like to try doing?"), "Be specific");
  await user.type(screen.getByLabelText("Who should the fictional counterpart play?"), "Colleague");
  await user.click(screen.getByRole("button", { name: "Start fictional rehearsal" }));
  await waitFor(() => expect(window.location.search).toBe("?rehearsal=created"));
  expect(parseRoute(window.location.pathname)).toEqual({ area: "chat" });
  window.history.replaceState(null, "", "/");
});
