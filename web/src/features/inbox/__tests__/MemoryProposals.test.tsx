// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function setup(path = "/inbox", loseAccept = false) {
  const proposals = [
    { id: "learning-memory", workspace_id: "w1", kind: "preference", text: "Prefer Java examples", personal: false, origin: "conversation", thread_id: "t1", state: "proposed", created_at: "2026-10-24T10:00:00Z" },
    { id: "personal-memory", workspace_id: null, kind: "preference", text: "Keep weekends quiet", personal: true, origin: "session", thread_id: "me", state: "proposed", created_at: "2026-10-24T10:00:00Z" },
  ];
  const writes: Record<string, unknown>[] = [];
  const app = renderApp(path, {}, (fake) => {
    const original = fake.fetch;
    vi.spyOn(fake, "fetch").mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/memory-proposals") && (!init?.method || init.method === "GET")) return Response.json({ items: proposals });
      if (url.includes("/memory-proposals/") && init?.method === "POST") {
        const body = JSON.parse(String(init.body)); writes.push(body);
        const id = url.split("/").at(-2); const proposal = proposals.find((p) => p.id === id)!;
        proposals.splice(proposals.indexOf(proposal), 1);
        if (loseAccept) throw new TypeError("lost response");
        return Response.json({ ...proposal, text: body.text ?? proposal.text, revision: "memory-r1" });
      }
      return original(input, init);
    });
  });
  return { ...app, writes, proposals };
}

it("shows learning proposals in Inbox without exposing personal proposals", async () => {
  setup();
  await screen.findByText("Prefer Java examples");
  expect(screen.queryByText("Keep weekends quiet")).toBeNull();
});

it("shows personal proposals in Me without exposing learning proposals", async () => {
  setup("/me");
  await screen.findByText("Keep weekends quiet");
  expect(screen.queryByText("Prefer Java examples")).toBeNull();
});

it("accepts the owner's corrected text and removes the confirmed proposal", async () => {
  const { writes } = setup(); const user = userEvent.setup();
  const card = await screen.findByRole("article", { name: "Remember: Prefer Java examples" });
  await user.click(within(card).getByRole("button", { name: "Correct" }));
  await user.clear(within(card).getByLabelText("Memory text"));
  await user.type(within(card).getByLabelText("Memory text"), "Prefer Java 21 examples");
  await user.click(within(card).getByRole("button", { name: "Save and remember" }));
  await waitFor(() => expect(screen.queryByText("Prefer Java examples")).toBeNull());
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({ text: "Prefer Java 21 examples", request_id: expect.any(String) });
});

it("checks saved proposals after a lost accept response without replaying the write", async () => {
  const { writes } = setup("/inbox", true); const user = userEvent.setup();
  const card = await screen.findByRole("article", { name: "Remember: Prefer Java examples" });
  await user.click(within(card).getByRole("button", { name: "Remember" }));
  await screen.findByText(/couldn't confirm/i);
  expect(within(card).getByRole("button", { name: "Remember" }).hasAttribute("disabled")).toBe(true);
  await user.click(within(card).getByRole("button", { name: "Check saved proposals" }));
  await waitFor(() => expect(screen.queryByText("Prefer Java examples")).toBeNull());
  expect(writes).toHaveLength(1);
});

it("does not accept a hidden correction after the owner cancels it", async () => {
  const { writes } = setup(); const user = userEvent.setup();
  const card = await screen.findByRole("article", { name: "Remember: Prefer Java examples" });
  await user.click(within(card).getByRole("button", { name: "Correct" }));
  await user.clear(within(card).getByLabelText("Memory text"));
  await user.type(within(card).getByLabelText("Memory text"), "Cancelled correction");
  await user.click(within(card).getByRole("button", { name: "Cancel correction" }));
  await user.click(within(card).getByRole("button", { name: "Remember" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect(writes[0]).not.toHaveProperty("text");
});
