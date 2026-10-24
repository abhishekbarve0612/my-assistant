// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { getCostCsv, getCostReport } from "./costs";
import { UNAUTHENTICATED } from "./client";
import { FakeServer } from "./fake";

afterEach(() => vi.unstubAllGlobals());
it("reads an empty report from the same-origin route with a cancelable read", async () => {
  const fake = new FakeServer();
  const fetcher = vi.fn(fake.fetch);
  vi.stubGlobal("fetch", fetcher);
  const controller = new AbortController();
  expect(await getCostReport(7, controller.signal)).toEqual({ days: 7, total_usd: "0.00", by_model: [], lines: [] });
  expect(fetcher).toHaveBeenCalledWith("/api/v1/usage/costs?days=7", expect.objectContaining({ credentials: "same-origin", signal: controller.signal }));
});
it.each([
  { days: 7, total_usd: null, by_model: [], lines: [] },
  { days: 30, total_usd: "0.00", by_model: [], lines: [] },
  { days: 7, total_usd: "NaN", by_model: [], lines: [] },
  { days: 7, total_usd: "0.00", by_model: [{ model: "model", calls: -1, cost_usd: "0.00" }], lines: [] },
])("rejects malformed or mismatched reports rather than inventing a free total: %j", async (data) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(data)));
  await expect(getCostReport(7)).rejects.toMatchObject({ code: "cost_contract" });
});
it("downloads a real CSV response using the same owner session", async () => {
  const fake = new FakeServer();
  vi.stubGlobal("fetch", fake.fetch);
  const csv = await getCostCsv(90);
  expect(await csv.text()).toContain("day,model,tier,calls,failed_calls");
  expect(fake.requests("GET", "/usage/costs")[0].path).toBe("/usage/costs?days=90&format=csv");
});
it("rejects an HTML error document returned as a successful download", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>Sign in</html>", { headers: { "Content-Type": "text/html" } })));
  await expect(getCostCsv(30)).rejects.toMatchObject({ code: "invalid_download" });
});
it("returns download authorization failures to the app's sign-in handler", async () => {
  const listener = vi.fn();
  window.addEventListener(UNAUTHENTICATED, listener);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ code: "unauthenticated", message: "Sign in again." }, { status: 401 })));
  try {
    await expect(getCostCsv(30)).rejects.toMatchObject({ status: 401 });
    expect(listener).toHaveBeenCalledOnce();
  } finally { window.removeEventListener(UNAUTHENTICATED, listener); }
});
