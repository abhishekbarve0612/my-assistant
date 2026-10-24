// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { DeferredPanel } from "./DeferredPanel";

afterEach(cleanup);
it("keeps a failed section recoverable without hiding its sibling", async () => {
  let failed = true;
  const load = vi.fn(async () => { if (failed) throw new Error("Chunk unavailable"); return { value: "Settings ready" }; });
  render(<><h2>Settings section</h2><DeferredPanel name="test settings" load={load}>{(module) => <p>{module.value}</p>}</DeferredPanel><input aria-label="Sibling draft" defaultValue="Keep this" /></>);
  const retry = await screen.findByRole("button", { name: "Retry test settings" });
  expect((screen.getByLabelText("Sibling draft") as HTMLInputElement).value).toBe("Keep this");
  failed = false; await userEvent.click(retry);
  expect(await screen.findByText("Settings ready")).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(2);
});
it("shows a named loading state while the section is opening", () => {
  const load = () => new Promise<{ value: string }>(() => {});
  render(<DeferredPanel name="test settings" load={load}>{(module) => <p>{module.value}</p>}</DeferredPanel>);
  expect(screen.getByRole("status").textContent).toContain("Loading test settings…");
});
