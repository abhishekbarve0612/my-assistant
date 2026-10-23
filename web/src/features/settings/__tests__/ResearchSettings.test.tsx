// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Web research settings", () => {
  it("says each engine needs its setting in .env when there is none", async () => {
    renderApp("/settings");
    expect(await screen.findByText(/SearXNG isn't set up: add ASSISTANT_SEARXNG_URL/)).toBeTruthy();
    expect(screen.getByText(/Brave isn't set up/)).toBeTruthy();
    expect(screen.getByText(/The app's search is off until one engine below is ready/)).toBeTruthy();
  });

  it("asks for a price before Brave is used, and saves the choice and the price", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings", {}, (f) => { f.research.brave_configured = true; });
    expect(await screen.findByText(/Brave is skipped until you enter its price/)).toBeTruthy();
    await user.click(screen.getByRole("radio", { name: /^App's search/ }));
    await waitFor(() => expect(fake.research.mode).toBe("search"));
    await user.type(screen.getByLabelText(/Brave price per 1,000 searches/), "5");
    await user.click(screen.getByRole("button", { name: "Save Brave price" }));
    await waitFor(() => expect(fake.research.brave_price_microusd).toBe(5000));
    expect(screen.queryByText(/Brave is skipped until/)).toBeNull();
    expect(screen.queryByText(/The app's search is off until/)).toBeNull();
  });

  it("shows a set-up SearXNG as ready and free, with no price to enter", async () => {
    renderApp("/settings", {}, (f) => { f.research.engines[0].configured = true; });
    expect(await screen.findByText("Ready, free")).toBeTruthy();
    expect(screen.queryByLabelText(/SearXNG price/)).toBeNull();
  });
});
