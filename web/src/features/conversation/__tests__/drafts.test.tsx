// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("recovers an unsent message after visiting Library and returning", async () => {
  const user = userEvent.setup();
  renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.type(await screen.findByLabelText("Message"), "Keep my unfinished question");
  if (!screen.queryByRole("link", { name: "Library" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await user.click(screen.getByRole("link", { name: "Library" }));
  await screen.findByRole("heading", { name: "Saved reading", level: 1 });
  await user.click(screen.getByRole("link", { name: "Study" }));
  await user.click(await screen.findByRole("link", { name: /Distributed systems/ }));
  await waitFor(() => expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toBe("Keep my unfinished question"));
});
