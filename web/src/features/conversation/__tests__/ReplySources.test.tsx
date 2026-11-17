// @vitest-environment jsdom
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); });

it("shows the material a finished reply cited, without ids", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.type(await screen.findByLabelText("Message"), "What does REQUIRES_NEW do?");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  const id = fake.lastTurn()!.id;
  act(() => fake.emit(id, "text_delta", { text: "It suspends the outer transaction [1]." }));
  expect(screen.queryByRole("region", { name: "Sources" })).toBeNull();
  act(() => fake.emit(id, "completed", { message_id: "m-cited", text: "It suspends the outer transaction [1].", sources: [
    { n: 1, kind: "my_note", id: "note-1", revision: "r1", location_id: null, label: "Spring docs · Transaction propagation" },
  ] }));
  const sources = await screen.findByLabelText("Sources");
  expect(within(sources).getByRole("link", { name: /Spring docs · Transaction propagation/ })).toBeTruthy();
  expect(sources.textContent).not.toContain("note-1");
});
