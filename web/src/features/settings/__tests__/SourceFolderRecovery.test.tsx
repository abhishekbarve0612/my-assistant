// @vitest-environment jsdom
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("clears a failed folder load after a successful retry", async () => {
  const user = userEvent.setup();
  renderApp("/settings#settings-source-folders", {}, (fake) => {
    fake.failNext("GET /source-folders", { status: 503, message: "Folder list unavailable." });
  });
  const section = await screen.findByRole("region", { name: "Source folders" });
  await user.click(await within(section).findByRole("button", { name: "Retry" }));
  await within(section).findByLabelText("Folder path");
  expect(within(section).queryByRole("alert")).toBeNull();
});

it("locks the folder fields during an add and confirms completion", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-source-folders");
  const section = await screen.findByRole("region", { name: "Source folders" });
  const path = await within(section).findByLabelText("Folder path") as HTMLInputElement;
  const kind = within(section).getByLabelText("Kind") as HTMLSelectElement;
  await user.type(path, "/Users/example/notes");
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith("/source-folders") && init?.method === "POST") await gate;
    return fake.fetch(input, init);
  });
  try {
    await user.click(within(section).getByRole("button", { name: "Add folder" }));
    expect(path.disabled).toBe(true);
    expect(kind.disabled).toBe(true);
  } finally { release(); }
  await within(section).findByText("Folder added. The first scan may take a few minutes.");
  expect(path.value).toBe("");
  await waitFor(() => expect(path.disabled).toBe(false));
  expect(fake.folders.map((folder) => folder.path)).toEqual(["/Users/example/notes"]);
  await user.click(within(section).getByRole("button", { name: "Remove /Users/example/notes" }));
  await within(section).findByText("Stopped reading /Users/example/notes. Files in the folder are unchanged.");
  expect(fake.folders).toHaveLength(0);
});

it("keeps the entered folder and kind when adding fails", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/settings#settings-source-folders");
  const section = await screen.findByRole("region", { name: "Source folders" });
  const path = await within(section).findByLabelText("Folder path") as HTMLInputElement;
  const kind = within(section).getByLabelText("Kind") as HTMLSelectElement;
  await user.type(path, "/Users/example/missing");
  await user.selectOptions(kind, "plain");
  fake.failNext("POST /source-folders", { status: 422, message: "This folder cannot be read." });
  await user.click(within(section).getByRole("button", { name: "Add folder" }));
  await within(section).findByText("This folder cannot be read.");
  expect(path.value).toBe("/Users/example/missing");
  expect(kind.value).toBe("plain");
  expect(path.disabled).toBe(false);
  expect(fake.folders).toHaveLength(0);
});
