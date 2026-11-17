// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { renderApp } from "../../../testing";

afterEach(cleanup);

it("shows where nightly backups go, makes one now, and reports a failure", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-backups");
  const section = await screen.findByRole("region", { name: "Backups" });
  expect(await within(section).findByText("No backup yet.")).toBeTruthy();
  expect(within(section).getByText("/Users/you/assistant-data/backups")).toBeTruthy();

  await user.click(within(section).getByRole("button", { name: "Back up now" }));
  expect(await within(section).findByText("Backed up.")).toBeTruthy();
  expect(within(section).getByText(/Last backup .*\(4\.0 MB\); 1 kept\./)).toBeTruthy();

  fake.connections.backupError = "No space left on device";
  await user.click(within(section).getByRole("button", { name: "Back up now" }));
  expect(await within(section).findByText("The backup failed: No space left on device")).toBeTruthy();
});

it("says when backups are turned off", async () => {
  renderApp("/settings#settings-backups", {}, (fake) => { fake.connections.backups = { ...fake.connections.backups, enabled: false, folder: null }; });
  expect(await screen.findByText(/Nightly backups are off/)).toBeTruthy();
});
