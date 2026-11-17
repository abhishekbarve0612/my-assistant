// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("moves keyboard focus with personal section shortcuts", async () => {
  renderApp("/me");
  const nav = await screen.findByRole("navigation", { name: "Personal page sections" });
  for (const [label, id] of [["Goals", "personal-goals"], ["Write", "personal-reflections"], ["Routine settings", "personal-routine"], ["About me", "about-heading"]]) {
    await userEvent.click(within(nav).getByRole("link", { name: label }));
    await waitFor(() => expect(document.activeElement?.id).toBe(id));
  }
});

it("keeps the About me anchor focusable while its data is still loading", async () => {
  const { fake } = renderApp("/settings");
  await screen.findByRole("heading", { name: "Settings", level: 1 });
  const base = fake.fetch;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => String(path).endsWith("/profile") ? new Promise<Response>(() => {}) : base(path, init));
  if (!screen.queryByRole("link", { name: "Me" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("link", { name: "Me" }));
  const nav = await screen.findByRole("navigation", { name: "Personal page sections" });
  await userEvent.click(within(nav).getByRole("link", { name: "About me" }));
  await waitFor(() => expect(document.activeElement?.id).toBe("about-heading"));
});
