// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("keeps an unfinished new thread while the phone disclosure is closed", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "assistant", "Your existing conversation.", "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  const toggle = await screen.findByText("New thread", { selector: "summary" });
  const disclosure = toggle.closest("details") as HTMLDetailsElement;
  expect(disclosure.open).toBe(false);
  expect(await screen.findByText("Your existing conversation.")).toBeTruthy();
  await user.click(toggle);
  await user.type(screen.getByRole("textbox", { name: "New thread" }), "Questions for later");
  await user.selectOptions(screen.getByLabelText("Start as"), "coach");
  await user.click(toggle);
  expect(disclosure.open).toBe(false);
  await user.click(toggle);
  expect((screen.getByRole("textbox", { name: "New thread" }) as HTMLInputElement).value).toBe("Questions for later");
  expect((screen.getByLabelText("Start as") as HTMLSelectElement).value).toBe("coach");
});
