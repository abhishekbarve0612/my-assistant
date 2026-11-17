// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import { renderApp } from "../../../testing";
import type { TraceKind } from "../../../api/contracts";

afterEach(cleanup);

const tutor: TraceKind = {
  name: "tutor", calls: 4, prompt_tokens: 8000, output_tokens: 600, cache_read_share: 0.5,
  mean_prompt_tokens: 2000, mean_tools_bytes: 4877, charged_microusd: 12000, median_ms: 2400,
};

describe("Usage traces", () => {
  it("shows cost per turn and a row per role", async () => {
    const { fake } = renderApp("/settings#settings-spending");
    fake.traces = {
      days: 7, models: { conversation: "m-big", background: "m-mid", light: "m-small" }, estimated: false, overall: tutor, by_kind: [tutor], recent: [],
      turns: { count: 2, mean_rounds: 2, mean_prompt_tokens: 4000, median_ms: 5000, mean_charged_microusd: 6000 },
    };
    const table = await screen.findByRole("table", { name: "By role or background job" });
    expect(within(table).getByRole("rowheader", { name: "Tutor" })).toBeTruthy();
    expect(within(table).getByText("50%")).toBeTruthy();
    const facts = screen.getByLabelText("Per turn");
    expect(within(facts).getByText("$0.0060")).toBeTruthy();
    expect(screen.queryByText(/are estimates/)).toBeNull();
    expect(screen.getByText(/light m-small/)).toBeTruthy();
  });

  it("says when nothing has been called yet", async () => {
    renderApp("/settings#settings-spending");
    expect(await screen.findByText("No model calls in the last 7 days.")).toBeTruthy();
  });

  it("keeps microdollar charges visible in token statistics", async () => {
    renderApp("/settings#settings-spending", {}, (fake) => {
      fake.traces = { days: 7, models: {}, estimated: false, overall: { ...tutor, charged_microusd: 3 }, by_kind: [{ ...tutor, charged_microusd: 3 }], recent: [], turns: null };
    });
    const table = await screen.findByRole("table", { name: "By role or background job" });
    expect(within(table).getByText("$0.000003")).toBeTruthy();
  });
});
