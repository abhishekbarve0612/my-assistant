// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads owner controls only on demand and keeps Cancel from saving a memory", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-memory-and-data", {}, (fake) => {
    fake.ownerControls.records = [{ id: "memory-1", text: "An example memory", revision: "1", kind: "fact", personal: false, workspace_id: null }];
  });
  await screen.findByRole("heading", { name: "Memory and data" });
  expect(fake.requests("GET", "/memory").filter((r) => r.path === "/memory" || r.path === "/memory-settings")).toHaveLength(0);
  await user.click(screen.getByText("Remembered facts", { selector: "summary" }));
  await screen.findByText("An example memory");
  await user.click(screen.getByRole("button", { name: "Correct" }));
  const dialog = await screen.findByRole("dialog");
  await user.clear(within(dialog).getByLabelText("Corrected memory"));
  await user.type(within(dialog).getByLabelText("Corrected memory"), "Do not save this");
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(fake.requests("PATCH", "/memory/")).toHaveLength(0);
  expect(fake.ownerControls.records[0].text).toBe("An example memory");
});

it("makes confirmed record deletion available from Settings and refreshes workspace navigation", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-memory-and-data", {}, (fake) => { fake.addWorkspace("Disposable demo workspace"); });
  await screen.findByText("Exports and deletion", { selector: "summary" });
  await user.click(screen.getByText("Exports and deletion", { selector: "summary" }));
  await user.selectOptions(await screen.findByLabelText("Record type"), "workspace");
  const choice = await within(await screen.findByLabelText("Record to delete")).findByRole("option", { name: "Disposable demo workspace" });
  await user.selectOptions(screen.getByLabelText("Record to delete"), (choice as HTMLOptionElement).value);
  await user.click(screen.getByRole("button", { name: "Review deletion" }));
  expect(fake.workspaces).toHaveLength(1);
  const dialog = await screen.findByRole("dialog");
  expect(dialog.textContent).toContain("Disposable demo workspace");
  await user.click(within(dialog).getByRole("button", { name: "Delete permanently" }));
  await screen.findByText("Record deleted.");
  await waitFor(() => expect(screen.queryByRole("link", { name: "Disposable demo workspace" })).toBeNull());
  expect(fake.workspaces).toHaveLength(0);
});

it("lists learning workspaces with a partial-data notice when personal-space lookup fails", async () => {
  const user = userEvent.setup();
  renderApp("/settings#settings-memory-and-data", {}, (fake) => {
    fake.addWorkspace("Learning is available");
    fake.failNext("GET /me/space", { status: 500 });
  });
  await user.click(await screen.findByText("Exports and deletion", { selector: "summary" }));
  await user.selectOptions(await screen.findByLabelText("Record type"), "workspace");
  await within(await screen.findByLabelText("Record to delete")).findByRole("option", { name: "Learning is available" });
  await screen.findByText(/Personal records could not be listed/);
});
