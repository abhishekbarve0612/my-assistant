// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

describe("Web research settings", () => {
  it("says each engine needs its setting in .env when there is none", async () => {
    renderApp("/settings#settings-web-research");
    expect(await screen.findByText(/SearXNG isn't set up: add ASSISTANT_SEARXNG_URL/)).toBeTruthy();
    expect(screen.getByText(/Brave isn't set up/)).toBeTruthy();
    expect(screen.getByText(/The app's search is off until one engine below is ready/)).toBeTruthy();
  });

  it("asks for a price before Brave is used, and saves the choice and the price", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings#settings-web-research", {}, (f) => { f.research.brave_configured = true; });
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
    renderApp("/settings#settings-web-research", {}, (f) => { f.research.engines[0].configured = true; });
    expect(await screen.findByText("Ready, free")).toBeTruthy();
    expect(screen.queryByLabelText(/SearXNG price/)).toBeNull();
  });

  it("locks price input during a save and preserves it after refusal", async () => {
    const { fake } = renderApp("/settings#settings-web-research");
    const input = await screen.findByLabelText(/Brave price per 1,000 searches/);
    await userEvent.type(input, "5.00");
    let finish: ((response: Response) => void) | undefined;
    const base = fake.fetch;
    vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => init?.method === "PATCH" && String(path).endsWith("/research/settings") ? new Promise<Response>((resolve) => { finish = resolve; }) : base(path, init));
    await userEvent.click(screen.getByRole("button", { name: "Save Brave price" }));
    expect((input as HTMLInputElement).disabled).toBe(true);
    finish!(Response.json({ code: "invalid", message: "Price refused." }, { status: 422 }));
    expect(await screen.findByText("Price refused.")).toBeTruthy();
    expect((input as HTMLInputElement).value).toBe("5.00");
    expect((input as HTMLInputElement).disabled).toBe(false);
  });

  it("recovers an unsaved search price after navigation without applying it", async () => {
    const { fake } = renderApp("/settings#settings-web-research");
    await userEvent.type(await screen.findByLabelText(/Brave price per 1,000 searches/), "5.00");
    if (!screen.queryByRole("link", { name: "Library" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("link", { name: "Library" }));
    await screen.findByRole("heading", { name: "Saved reading", level: 1 });
    await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await userEvent.click(await screen.findByRole("link", { name: "Web research" }));
    expect((await screen.findByLabelText(/Brave price per 1,000 searches/) as HTMLInputElement).value).toBe("5.00");
    expect(fake.research.brave_price_microusd).toBeNull();
    expect(fake.requests("PATCH", "/research/settings")).toHaveLength(0);
  });

  it("requires a reload after an unconfirmed search price write", async () => {
    const { fake } = renderApp("/settings#settings-web-research");
    const input = await screen.findByLabelText(/Brave price per 1,000 searches/);
    await userEvent.type(input, "5.00");
    fake.failNext("PATCH /research/settings", { network: true });
    await userEvent.click(screen.getByRole("button", { name: "Save Brave price" }));
    const reload = await screen.findByRole("button", { name: "Reload research settings" });
    expect(input.matches(":disabled")).toBe(true);
    await userEvent.click(reload);
    await waitFor(() => expect(input.matches(":disabled")).toBe(false));
    expect((input as HTMLInputElement).value).toBe("5.00");
  });

  it("rejects a recovered price draft when its saved base changed elsewhere", async () => {
    const { fake } = renderApp("/settings#settings-web-research");
    await userEvent.type(await screen.findByLabelText(/Brave price per 1,000 searches/), "5.00");
    if (!screen.queryByRole("link", { name: "Library" })) await userEvent.click(await screen.findByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("link", { name: "Library" }));
    await screen.findByRole("heading", { name: "Saved reading", level: 1 });
    fake.research.brave_price_microusd = 7000;
    await userEvent.click(screen.getByRole("link", { name: "Settings" }));
  await userEvent.click(await screen.findByRole("link", { name: "Web research" }));
    expect((await screen.findByLabelText(/Brave price per 1,000 searches/) as HTMLInputElement).value).toBe("7.00");
    expect(await screen.findByText(/Brave price changed elsewhere/)).toBeTruthy();
    expect(fake.requests("PATCH", "/research/settings")).toHaveLength(0);
  });
});
