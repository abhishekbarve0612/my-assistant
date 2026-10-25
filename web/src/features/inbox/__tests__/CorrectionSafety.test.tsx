// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { sampleAction } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function setup(pending = false) {
  return renderApp("/inbox", {}, (fake) => {
    const workspace = fake.addWorkspace("Learning");
    fake.actions.push(sampleAction({ id: "a1", workspace_id: workspace.id }));
    fake.proposals.push({ id: "p1", field: "directness", value: "gentle", reason: "Suggested preference", origin_message_id: null, created_at: "2026-10-25T04:00:00Z" });
    if (pending) {
      const original = fake.fetch;
      vi.spyOn(fake, "fetch").mockImplementation((input, init) => init?.method === "POST" ? new Promise<Response>(() => {}) : original(input, init));
    }
  });
}

it("locks action correction fields and cancellation while acceptance is pending", async () => {
  setup(true); const user = userEvent.setup();
  const card = await screen.findByRole("article", { name: /split-vote/i });
  await user.click(within(card).getByRole("button", { name: "Correct" }));
  await user.click(within(card).getByRole("button", { name: "Save and accept" }));
  for (const name of ["Title", "Minutes", "Done when"]) expect((within(card).getByLabelText(name) as HTMLInputElement).matches(":disabled")).toBe(true);
  expect(within(card).getByRole("button", { name: "Cancel" }).matches(":disabled")).toBe(true);
});

it("locks canonical choice cards while a corrected profile acceptance is pending", async () => {
  setup(true); const user = userEvent.setup();
  const card = await screen.findByRole("article", { name: /directness/i });
  await user.click(within(card).getByRole("button", { name: "Correct" }));
  await user.click(within(card).getByRole("button", { name: "Save and accept" }));
  expect(within(card).getAllByRole("radio").every((radio) => radio.matches(":disabled"))).toBe(true);
  expect(within(card).getByRole("button", { name: "Cancel" }).matches(":disabled")).toBe(true);
});

it("explains invalid minutes, associates the error, and focuses the invalid field on submission", async () => {
  const { fake } = setup(); const user = userEvent.setup();
  const card = await screen.findByRole("article", { name: /split-vote/i });
  await user.click(within(card).getByRole("button", { name: "Correct" }));
  const minutes = within(card).getByLabelText("Minutes");
  await user.clear(minutes); await user.type(minutes, "721");
  await user.click(within(card).getByRole("button", { name: "Save and accept" }));
  const error = within(card).getByText("Enter a whole number from 1 to 720.");
  expect(minutes.getAttribute("aria-describedby")).toBe(error.id);
  expect(minutes.getAttribute("aria-invalid")).toBe("true");
  await waitFor(() => expect(document.activeElement).toBe(minutes));
  expect(fake.requests("POST", "/actions/a1/transitions")).toHaveLength(0);
});
