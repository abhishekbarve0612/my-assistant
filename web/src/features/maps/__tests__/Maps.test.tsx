// @vitest-environment jsdom
import { StrictMode } from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
import { FakeServer } from "../../../api/fake";
import { MapPanel } from "../MapPanel";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("shows a finished map proposal after StrictMode restarts its effect", async () => {
  const fake = new FakeServer();
  const workspace = fake.addWorkspace("System design");
  vi.stubGlobal("fetch", fake.fetch);
  render(<StrictMode><MapPanel workspaceId={workspace.id} /></StrictMode>);
  await userEvent.type(await screen.findByLabelText("What do you want to learn?"), "Learn queues");
  await userEvent.click(screen.getByRole("button", { name: "Make the map" }));
  expect(await screen.findByRole("heading", { name: "Proposed: Learn queues" })).toBeTruthy();
});

it("proposes a starter map, accepts it and opens Learn mode on a topic", async () => {
  const { fake } = renderApp("/learn", {}, (f) => { f.addWorkspace("System design"); });
  const map = await screen.findByRole("region", { name: "Learning map" });
  await userEvent.click(await within(map).findByRole("button", { name: "Propose High-level design" }));
  await userEvent.click(await within(map).findByRole("button", { name: "Use this map" }));
  expect(await within(map).findByText(/Next up:/)).toBeTruthy();
  await userEvent.click(within(map).getByRole("button", { name: /Indexes.*(not started|practising|shaky|fading)/ }));
  await userEvent.click(await within(map).findByRole("button", { name: "Learn this" }));
  await waitFor(() => expect(window.location.pathname).toMatch(/\/workspaces\/.+\/threads\/.+/));
  const bar = await screen.findByRole("status", { name: "Learn mode" });
  expect(within(bar).getByText("Warm-up").getAttribute("aria-current")).toBe("step");
  expect(fake.maps.learn).toHaveLength(1);
  await userEvent.click(within(bar).getByRole("button", { name: "Switch to Answer mode" }));
  await waitFor(() => expect(screen.queryByRole("status", { name: "Learn mode" })).toBeNull());
  expect(fake.maps.learn[0].state).toBe("ended");
});

it("plans today's session, walks it in order and closes it", async () => {
  const { fake } = renderApp("/today", {}, (f) => { const w = f.addWorkspace("System design"); f.maps.addMap(w.id); });
  const card = await screen.findByRole("region", { name: "Today's session" });
  expect(within(card).getByText("Warm up: 2 recall questions")).toBeTruthy();
  expect(within(card).getByText(/Lab: B\+tree index depth/)).toBeTruthy();
  await userEvent.click(within(card).getByRole("button", { name: "45 min" }));
  await userEvent.click(within(card).getByRole("button", { name: "Start the session" }));
  expect(await within(card).findByText("Weakest first, mixed across topics.")).toBeTruthy();
  for (let part = 0; part < 3; part++) await userEvent.click(await within(card).findByRole("button", { name: "Done, next part" }));
  await userEvent.type(within(card).getByLabelText(/One line on how it went/), "Indexes clicked.");
  await userEvent.click(within(card).getByRole("button", { name: "Close the session" }));
  expect(await within(card).findByText(/Closed for today: “Indexes clicked.”/)).toBeTruthy();
  expect(fake.maps.sessions[0].state).toBe("closed");
});

it("hides today's session when there is nothing to do but close", async () => {
  renderApp("/today", {}, (f) => { f.addWorkspace("Empty"); });
  await screen.findByRole("heading", { name: "Today" });
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByRole("region", { name: "Today's session" })).toBeNull();
});

it("makes a map from a goal, nests it, and breaks a topic down after his OK", async () => {
  const { fake } = renderApp("/learn", {}, (f) => { f.addWorkspace("System design"); });
  const map = await screen.findByRole("region", { name: "Learning map" });
  await userEvent.click(within(map).getByRole("radio", { name: "A goal" }));
  await userEvent.type(within(map).getByLabelText("What do you want to learn?"), "learn system design");
  await userEvent.type(within(map).getByLabelText(/Extra instruction/), "go deep on queues");
  await userEvent.click(within(map).getByRole("button", { name: "Make the map" }));
  const proposal = await within(map).findByText(/Proposed: learn system design/);
  expect(within(proposal.closest("article")!).getByText(/17 topics on 2 levels, made from your goal\. Your instruction: “go deep on queues”/)).toBeTruthy();
  expect(fake.maps.maps[0].made_from).toBe("goal");
  await userEvent.click(within(map).getByRole("button", { name: "Use this map" }));
  expect(await within(map).findByText("4 of 16 done · 2 levels")).toBeTruthy();

  const caret = within(map).getByRole("button", { name: "Show the 2 topics under Queues and streams" });
  expect(within(map).queryByText("Kafka partitions")).toBeNull();
  await userEvent.click(caret);
  expect(within(map).getByText("Kafka partitions")).toBeTruthy();
  await userEvent.click(within(map).getByRole("button", { name: /Kafka consumer groups/ }));
  expect(await within(map).findByRole("button", { name: "Queues and streams" })).toBeTruthy(); // the path

  await userEvent.click(within(map).getByRole("button", { name: /Rate limiting.*not started/ }));
  await userEvent.type(await within(map).findByLabelText(/Break this down/), "algorithms only");
  await userEvent.click(within(map).getByRole("button", { name: "Break this down" }));
  expect(await within(map).findByText("Proposed under Rate limiting")).toBeTruthy();
  expect(within(map).getByText(/Your instruction: “algorithms only”/)).toBeTruthy();
  await userEvent.click(within(map).getByRole("button", { name: "Add these topics" }));
  await waitFor(() => expect(within(map).getByText("4 of 17 done · 2 levels")).toBeTruthy());
  expect(fake.maps.breakdowns[0].state).toBe("accepted");
  expect(within(map).getByRole("button", { name: "Show the 2 topics under Rate limiting" })).toBeTruthy();
});

it("finds pages for a topic, saves the ones he picks, and makes notes linked to it", async () => {
  const { fake } = renderApp("/learn", {}, (f) => { const w = f.addWorkspace("System design"); f.maps.addNestedMap(w.id, "active"); });
  const map = await screen.findByRole("region", { name: "Learning map" });
  await userEvent.click(await within(map).findByRole("button", { name: /Caching.*not started/ }));
  const notes = await within(map).findByRole("region", { name: "Notes for Caching" });
  await userEvent.click(await within(notes).findByRole("button", { name: "Find pages" }));
  const boxes = await within(notes).findAllByRole("checkbox");
  expect(boxes.filter((b) => (b as HTMLInputElement).checked)).toHaveLength(3);
  await userEvent.click(boxes[2]);
  await userEvent.click(within(notes).getByRole("button", { name: "Save these pages" }));
  expect(await within(notes).findByText(/From 2 sources · free in demo mode/)).toBeTruthy();
  await userEvent.click(within(notes).getByRole("button", { name: "Make notes" }));
  expect(await within(notes).findByRole("link", { name: "Caching: notes" })).toBeTruthy();
  expect(fake.maps.topicNotes.size).toBe(1);
});

it("draws the graph and opens a topic at its level from a dot or a note's [[link]]", async () => {
  const { fake } = renderApp("/learn", {}, (f) => {
    const w = f.addWorkspace("System design");
    f.maps.addNestedMap(w.id, "active");
    f.addNote(w.id, "my_note", "Queue notes", "# Queues\nSee [[Kafka consumer groups]] and [[Backpressure]].");
  });
  const map = await screen.findByRole("region", { name: "Learning map" });
  await userEvent.click(await within(map).findByRole("button", { name: "Graph" }));
  const drawn = await within(map).findByRole("group", { name: "Graph of topics, notes and sources" });
  expect(within(map).getByText(/17 topics, 1 notes, 0 sources, 1 missing notes/)).toBeTruthy();
  await userEvent.click(within(drawn).getByRole("button", { name: /^Topic: Kafka partitions, in .*, 1 link$/ }));
  expect(await within(map).findByRole("button", { name: "Hide the 2 topics under Queues and streams" })).toBeTruthy();
  expect(within(map).getByRole("region", { name: "Notes for Kafka partitions" })).toBeTruthy();
  expect(fake.maps.maps).toHaveLength(1);
});

it("shows a note's [[links]] and opens the linked topic at its level", async () => {
  renderApp("/", {}, (f) => {
    const w = f.addWorkspace("System design");
    f.maps.addNestedMap(w.id, "active");
    const note = f.addNote(w.id, "my_note", "Queue notes", "# Queues\nSee [[Kafka consumer groups|consumer groups]] and [[Backpressure]].");
    return `/library/notes/${note.id}`;
  });
  const links = await screen.findByRole("region", { name: "Links" });
  expect(within(links).getByText("Backpressure (nothing yet)")).toBeTruthy();
  expect(within(links).getByRole("group", { name: "This note's neighbours" })).toBeTruthy();
  await userEvent.click(within(links).getByRole("link", { name: "consumer groups" }));
  await waitFor(() => expect(window.location.pathname).toBe("/learn"));
  const map = await screen.findByRole("region", { name: "Learning map" });
  expect(await within(map).findByRole("region", { name: "Notes for Kafka consumer groups" })).toBeTruthy();
});

it("lays the same graph out the same way every time", async () => {
  const { layout } = await import("../graphLayout");
  const dots = ["a", "b", "c"].map((id) => ({ id, kind: "topic" as const, label: id, links: 1 }));
  const edges = [{ source: "a", target: "b", kind: "parent" as const }];
  const first = layout(dots, edges, 400, 300);
  expect(layout(dots, edges, 400, 300)).toEqual(first);
  for (const p of first) { expect(p.x).toBeGreaterThanOrEqual(0); expect(p.x).toBeLessThanOrEqual(400); expect(p.y).toBeLessThanOrEqual(300); }
});
