// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Web research settings", () => {
  it("says Brave needs a key in .env when there is none", async () => {
    renderApp("/settings");
    expect(await screen.findByText(/Brave isn't set up/)).toBeTruthy();
  });

  it("asks for a price before Brave is used, and saves the choice and the price", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings", {}, (f) => { f.research.brave_configured = true; });
    expect(await screen.findByText(/Brave is off until you enter its price/)).toBeTruthy();
    await user.click(screen.getByRole("radio", { name: /^Brave/ }));
    await waitFor(() => expect(fake.research.mode).toBe("brave"));
    await user.type(screen.getByLabelText(/Brave price per 1,000 searches/), "5");
    await user.click(screen.getByRole("button", { name: "Save price" }));
    await waitFor(() => expect(fake.research.brave_price_microusd).toBe(5000));
    expect(screen.queryByText(/Brave is off until/)).toBeNull();
  });
});
