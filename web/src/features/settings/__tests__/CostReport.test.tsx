// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const report = {
  days: 30, total_usd: "0.000003",
  by_model: [{ model: "local:test", calls: 2, cost_usd: "0.00" }, { model: "paid:test", calls: 3, cost_usd: "0.000003" }],
  lines: [
    { day: "2026-10-23", model: "paid:test", tier: "conversation", calls: 3, failed_calls: 1, input_tokens: 2100, output_tokens: 30, cache_read_tokens: 100, cache_write_tokens: 0, cost_usd: "0.000003", unpriced_calls: 2 },
    { day: "2026-10-22", model: "local:test", tier: "light", calls: 2, failed_calls: 0, input_tokens: 80, output_tokens: 20, cache_read_tokens: 0, cache_write_tokens: 0, cost_usd: "0.00", unpriced_calls: 0 },
  ],
};

function setup(reply: (url: URL) => Response | Promise<Response> = () => Response.json(report)) {
  const app = renderApp("/settings#settings-spending");
  const base = app.fake.fetch;
  const fetcher = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://fake.local");
    return url.pathname === "/api/v1/usage/costs" ? reply(url) : base(input, init);
  });
  vi.stubGlobal("fetch", fetcher);
  return { ...app, fetcher };
}

it("shows recorded charges without rounding small amounts to zero or hiding unpriced calls", async () => {
  setup();
  // The first test in the file also pays for loading the Settings sections; give it room.
  const facts = await screen.findByLabelText("Cost history summary", {}, { timeout: 5000 });
  expect(within(facts).getByText("$0.000003")).toBeTruthy();
  expect(within(facts).getByText("5")).toBeTruthy();
  expect(screen.getByText(/2 calls have no recorded price/)).toBeTruthy();
  const table = screen.getByRole("table", { name: "Cost by model" });
  expect(within(table).getByRole("rowheader", { name: "local:test" }).closest("tr")?.textContent).toContain("$0.00");
  await userEvent.click(screen.getByText("Daily cost and token details"));
  const daily = screen.getByRole("table", { name: "Daily model usage" });
  expect(within(daily).getByText("Oct 23, 2026")).toBeTruthy();
  expect(within(daily).getByText("2,100")).toBeTruthy();
  expect(within(daily).getByText("100")).toBeTruthy();
});

it("explains an empty report without presenting it as missing usage", async () => {
  setup(() => Response.json({ days: 30, total_usd: "0.00", by_model: [], lines: [] }));
  expect(await screen.findByText("No model calls recorded in the last 30 days.")).toBeTruthy();
  expect(screen.queryByRole("table", { name: "Cost by model" })).toBeNull();
});

it("retries history independently of spending-limit fields", async () => {
  let failed = true;
  const { fake } = setup(() => failed ? Response.json({ code: "offline", message: "History is unavailable." }, { status: 503 }) : Response.json(report));
  await userEvent.type(await screen.findByLabelText("Per day (USD)"), "2.50");
  await userEvent.click(await screen.findByRole("button", { name: "Retry cost history" }).then((button) => { failed = false; return button; }));
  expect(await screen.findByLabelText("Cost history summary")).toBeTruthy();
  expect((screen.getByLabelText("Per day (USD)") as HTMLInputElement).value).toBe("2.50");
  expect(fake.requests("PATCH", "/budgets")).toHaveLength(0);
});

it("keeps the loaded period explicit when a newer period fails", async () => {
  setup((url) => url.searchParams.get("days") === "7" ? Response.json({ code: "offline", message: "History is unavailable." }, { status: 503 }) : Response.json(report));
  await screen.findByLabelText("Cost history summary");
  await userEvent.selectOptions(screen.getByLabelText("Cost history period"), "7");
  expect(await screen.findByText("Showing the last loaded 30-day report. The 7-day report could not be loaded.")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Download CSV" }) as HTMLButtonElement).disabled).toBe(true);
});

it("ignores late results from a superseded period", async () => {
  let resolveOld: ((response: Response) => void) | undefined;
  setup((url) => url.searchParams.get("days") === "7" ? new Promise<Response>((resolve) => { resolveOld = resolve; }) : Response.json({ ...report, days: Number(url.searchParams.get("days")) }));
  await screen.findByLabelText("Cost history summary");
  await userEvent.selectOptions(screen.getByLabelText("Cost history period"), "7");
  await waitFor(() => expect(resolveOld).toBeTypeOf("function"));
  await userEvent.selectOptions(screen.getByLabelText("Cost history period"), "90");
  await screen.findByText("Last 90 days", { selector: "p" });
  resolveOld!(Response.json({ ...report, days: 7, total_usd: "999.00" }));
  await waitFor(() => expect(screen.queryByText("$999.00")).toBeNull());
  expect(screen.getByText("Last 90 days", { selector: "p" })).toBeTruthy();
});

it("bounds daily rows and lets the owner see more", async () => {
  const lines = Array.from({ length: 28 }, (_, i) => ({ ...report.lines[0], model: `model-${i}` }));
  setup(() => Response.json({ ...report, lines }));
  await screen.findByLabelText("Cost history summary");
  await userEvent.click(screen.getByText("Daily cost and token details"));
  const table = screen.getByRole("table", { name: "Daily model usage" });
  expect(within(table).getAllByRole("row")).toHaveLength(26);
  await userEvent.click(screen.getByRole("button", { name: "Show more daily rows" }));
  expect(within(table).getAllByRole("row")).toHaveLength(29);
});

it("downloads the selected report once and keeps export failures inside Settings", async () => {
  let csvFailed = true;
  const create = vi.fn(() => "blob:costs");
  const revoke = vi.fn();
  vi.stubGlobal("URL", URL);
  URL.createObjectURL = create; URL.revokeObjectURL = revoke;
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const { fetcher } = setup((url) => url.searchParams.get("format") === "csv"
    ? csvFailed ? Response.json({ code: "offline", message: "Export is unavailable." }, { status: 503 }) : new Response("day,model\n2026-10-23,paid:test", { headers: { "Content-Type": "text/csv" } })
    : Response.json(report));
  await screen.findByLabelText("Cost history summary");
  await userEvent.click(screen.getByRole("button", { name: "Download CSV" }));
  expect(await screen.findByText("Export is unavailable.")).toBeTruthy();
  expect(click).not.toHaveBeenCalled();
  csvFailed = false;
  await userEvent.click(screen.getByRole("button", { name: "Download CSV" }));
  await waitFor(() => expect(click).toHaveBeenCalledOnce());
  expect(fetcher.mock.calls.filter(([input]) => String(input).includes("format=csv"))).toHaveLength(2);
  expect(revoke).toHaveBeenCalledWith("blob:costs");
  expect(await screen.findByText("CSV download started for the last 30 days.")).toBeTruthy();
});
