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
it("never passes the previous route's module to a new renderer", async () => {
  const first = async () => ({ value: "First route" });
  const second = () => new Promise<{ value: string }>(() => {});
  const view = render(<DeferredPanel name="first" load={first}>{module => <p>{module.value}</p>}</DeferredPanel>);
  await screen.findByText("First route");
  const renderSecond = vi.fn((module: { value: string }) => <p>{module.value}</p>);
  view.rerender(<DeferredPanel name="second" load={second}>{renderSecond}</DeferredPanel>);
  expect(renderSecond).not.toHaveBeenCalled();
  expect(screen.getByRole("status").textContent).toContain("Loading second…");
});

it.each([
  "Failed to fetch dynamically imported module: /assets/MeView-old.js",
  "Importing a module script failed.",
  "error loading dynamically imported module: /assets/LibraryView-old.js",
  "Unable to preload CSS for /assets/DsaView-old.css",
])("offers an explicit reload for unavailable app files: %s", async message => {
  const load = async () => { throw new TypeError(message); };
  render(<><DeferredPanel name="Library" load={load}>{() => <p>Ready</p>}</DeferredPanel><input aria-label="Unfinished writing" defaultValue="Keep my writing" /></>);
  await screen.findByRole("button", { name: "Reload app" });
  expect(screen.getByRole("alert").textContent).toMatch(/app files/i);
  expect((screen.getByLabelText("Unfinished writing") as HTMLInputElement).value).toBe("Keep my writing");
  expect(screen.queryByRole("button", { name: "Retry Library" })).toBeNull();
});
