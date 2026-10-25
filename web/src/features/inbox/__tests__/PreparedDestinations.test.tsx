// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("opens the exact prepared exercise without creating another one or hiding attempts", async () => {
  const { fake } = renderApp("/inbox", {}, (f) => {
    const workspace = f.addWorkspace("Practice");
    f.focus.addPrepared(workspace.id, { kind: "exercise", target_label: "Ordering", result: { exercise_id: "prepared-exact" } });
    const original = f.fetch;
    vi.spyOn(f, "fetch").mockImplementation((input, init) => String(input).endsWith("/exercises/prepared-exact")
      ? Promise.resolve(Response.json({ id: "prepared-exact", workspace_id: workspace.id, target: { kind: "misconception", id: "m1", label: "Ordering" }, format: "apply", format_label: "Apply it", state: "ready", prompt: "The exact prepared question", hint: "", rubric: [], source_ref: null, grade_state: null, marks: [] }))
      : original(input, init));
  });
  await userEvent.click(await screen.findByRole("link", { name: "Open practice" }));
  expect(window.location.search).toContain("exercise=prepared-exact");
  await screen.findByText("The exact prepared question");
  expect(screen.getByRole("region", { name: "New attempt" })).toBeTruthy();
  expect(fake.requests("POST", "/misconceptions/m1/exercises")).toHaveLength(0);
});

it("keeps an unavailable exact exercise honest instead of substituting or generating", async () => {
  renderApp("/", {}, (f) => `/workspaces/${f.addWorkspace("Practice").id}/practice?exercise=missing-exercise`);
  await screen.findByText("The prepared exercise isn't available in this workspace. No replacement was created.");
  expect(screen.getByRole("region", { name: "New attempt" })).toBeTruthy();
});

it("does not expose an exercise returned for another workspace", async () => {
  renderApp("/", {}, (f) => {
    const workspace = f.addWorkspace("Practice"); const original = f.fetch;
    vi.spyOn(f, "fetch").mockImplementation((input, init) => String(input).endsWith("/exercises/wrong-scope")
      ? Promise.resolve(Response.json({ id: "wrong-scope", workspace_id: "another-workspace", state: "ready", prompt: "Private other-workspace prompt" }))
      : original(input, init));
    return `/workspaces/${workspace.id}/practice?exercise=wrong-scope`;
  });
  await screen.findByText("The prepared exercise isn't available in this workspace. No replacement was created.");
  expect(screen.queryByText("Private other-workspace prompt")).toBeNull();
});

it("opens the exact prepared reference location and revision", async () => {
  const requests: string[] = [];
  renderApp("/inbox", {}, (f) => {
    const workspace = f.addWorkspace("Reading");
    f.focus.addPrepared(workspace.id, { kind: "reference", result: { source_id: "stored-source", location_id: "place-2", revision: "saved-revision", kind: "source", title: "Ordering" } });
    const original = f.fetch;
    vi.spyOn(f, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/sources/stored-source/locations/place-2")) { requests.push(url); return Promise.resolve(Response.json({ title: "Ordering", heading: "Exact passage", text: "Prepared passage", current: false, kind: "source", revision: "saved-revision" })); }
      return original(input, init);
    });
  });
  const card = await screen.findByRole("article", { name: "Reference: Ordering" });
  await userEvent.click(within(card).getByRole("button", { name: "Open prepared reference" }));
  await screen.findByText("Prepared passage");
  expect(requests).toEqual(["/api/v1/sources/stored-source/locations/place-2?revision=saved-revision"]);
});

it("labels legacy references missing exact identity without claiming an exact link", async () => {
  renderApp("/inbox", {}, (f) => {
    f.focus.addPrepared(f.addWorkspace("Reading").id, { kind: "reference", result: { title: "Legacy reference", source_id: "stored-source", location_id: "place-2" } });
  });
  await screen.findByText("The exact prepared reference isn't available. You can browse this workspace's material.");
  expect(screen.queryByRole("button", { name: "Open prepared reference" })).toBeNull();
});
