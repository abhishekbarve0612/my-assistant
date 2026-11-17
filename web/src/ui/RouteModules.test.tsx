// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("navigates between deferred pages without rendering another page's exports", async () => {
  renderApp("/projects");
  const user = userEvent.setup();
  await screen.findByRole("heading", { name: "Project practice", level: 1 });
  for (const name of ["DSA practice", "Practice", "Me", "Interview", "Library", "Project practice"]) {
    if (!screen.queryByRole("link", { name })) await user.click(screen.getByRole("button", { name: "More" }));
    await user.click(screen.getByRole("link", { name }));
    expect(await screen.findByRole("heading", { name: name === "Library" ? "Saved reading" : name, level: 1 })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeTruthy();
  }
});
