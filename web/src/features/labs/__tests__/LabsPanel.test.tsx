// @vitest-environment jsdom
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer } from "../../../api/fake";
import { LabsPanel } from "../LabsPanel";
import { renderApp } from "../../../testing";
import { writeDraft } from "../../../drafts";
import { DebriefEvidence } from "../../debrief/DebriefEvidence";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });
function setup() {
  const fake = new FakeServer(); const workspace = fake.addWorkspace("Java"); vi.stubGlobal("fetch", fake.fetch);
  return { fake, workspace };
}
it("opens the exact debrief lab inside its workspace without running automatically", async () => {
  const { fake } = renderApp("/today", {}, (f) => {
    const w = f.addWorkspace("Java"); return `/workspaces/${w.id}/practice?lab=hashmap`;
  });
  await screen.findByRole("heading", { name: /HashMap/ });
  expect(screen.getByRole("button", { name: "Run with prediction" })).toBeTruthy();
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});
it("keeps the prediction before the result and displays the server's arithmetic feedback", async () => {
  const { fake, workspace } = setup(); render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await userEvent.selectOptions(await screen.findByLabelText("Predict this output"), "resizes");
  await userEvent.type(await screen.findByLabelText("Your prediction"), "6");
  await userEvent.click(screen.getByRole("button", { name: "Run with prediction" }));
  const result = await screen.findByRole("region", { name: "Latest computed result" });
  expect(within(result).getByText(/Close/)).toBeTruthy();
  expect(within(result).getByText(/you predicted 6; computed 7/)).toBeTruthy();
  expect(fake.requests("POST", "/labs/hashmap/run")[0].body?.workspace_id).toBe(workspace.id);
});
it("retains the original run receipt after a lost response and across remount", async () => {
  const { fake, workspace } = setup();
  let lose = true;
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (lose && init?.method === "POST" && String(url).endsWith("/run")) { lose = false; throw new TypeError("response lost"); }
    return response;
  });
  const view = render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await userEvent.type(await screen.findByLabelText("Your prediction"), "6");
  await userEvent.click(screen.getByRole("button", { name: "Run with prediction" }));
  await screen.findByRole("button", { name: "Check original run" }); view.unmount();
  render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await userEvent.click(await screen.findByRole("button", { name: "Check original run" }));
  await screen.findByRole("region", { name: "Latest computed result" });
  const calls = fake.requests("POST", "/labs/hashmap/run");
  expect(calls).toHaveLength(2); expect(calls[0].body).toEqual(calls[1].body);
  expect(fake.labs.runs).toHaveLength(1);
});
it("validates required predictions before dispatch and distinguishes old results from edited inputs", async () => {
  const { fake, workspace } = setup(); render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await userEvent.click(await screen.findByRole("button", { name: "Run with prediction" }));
  await screen.findByText(/Enter a finite prediction/);
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
  await userEvent.type(screen.getByLabelText("Your prediction"), "6");
  await userEvent.click(screen.getByRole("button", { name: "Run with prediction" }));
  await screen.findByRole("region", { name: "Latest computed result" });
  await userEvent.clear(screen.getByLabelText("Your prediction")); await userEvent.type(screen.getByLabelText("Your prediction"), "8");
  expect(screen.getByText(/Inputs changed since this result/)).toBeTruthy();
});
it("does not show another workspace's run through an evidence link", async () => {
  const { fake, workspace } = setup();
  fake.labs.runs.push({ ...fake.labs.sample, id: "elsewhere", workspace_id: "another" });
  render(<LabsPanel workspaceId={workspace.id} labId="hashmap" runId="elsewhere" />);
  await screen.findByText(/cited run isn't available in this workspace/);
  expect(screen.queryByRole("region", { name: "Cited lab result" })).toBeNull();
});
it("keeps invalid or missing labs explicit instead of selecting another lab", async () => {
  const { fake, workspace } = setup(); render(<LabsPanel workspaceId={workspace.id} labId="removed" />);
  await screen.findByText(/lab isn't available/);
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});

it("validates parameter bounds and restores a server-supplied preset without running", async () => {
  const { fake, workspace } = setup(); render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  const entries = await screen.findByLabelText("Entries");
  await userEvent.clear(entries); await userEvent.type(entries, "-1");
  await userEvent.type(screen.getByLabelText("Your prediction"), "6");
  await userEvent.click(screen.getByRole("button", { name: "Run with prediction" }));
  await screen.findByText(/Enter a whole number from 0 to 100000000/);
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
  await userEvent.selectOptions(screen.getByLabelText("Use a preset"), "default");
  expect((entries as HTMLInputElement).value).toBe("1000");
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});

it("opens an exact stored run without recomputing or treating it as current inputs", async () => {
  const { fake, workspace } = setup();
  fake.labs.runs.push({ ...fake.labs.sample, id: "cited-run", workspace_id: workspace.id });
  render(<LabsPanel workspaceId={workspace.id} labId="hashmap" runId="cited-run" />);
  const cited = await screen.findByRole("region", { name: "Cited lab result" });
  expect(within(cited).getByText(/you predicted 6; computed 7/)).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Latest computed result" })).toBeNull();
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});

it("doesn't erase a newer tab's pending receipt when an older run completes", async () => {
  const { fake, workspace } = setup();
  let finish: (() => void) | undefined; let hold = true;
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (hold && init?.method === "POST" && String(url).endsWith("/run")) { hold = false; await new Promise<void>((resolve) => { finish = resolve; }); }
    return fake.fetch(url, init);
  });
  const view = render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await userEvent.type(await screen.findByLabelText("Your prediction"), "6");
  await userEvent.click(screen.getByRole("button", { name: "Run with prediction" }));
  const key = `lab:${workspace.id}:hashmap`; const storageKey = `assistant:draft:v1:${key}`;
  const saved = JSON.parse(localStorage.getItem(storageKey)!).value;
  await act(async () => {
    writeDraft(key, { ...saved, guess: "8", pending: { ...saved.pending, request_id: "newer-tab-run" } });
    // A background tab can finish its response before receiving the storage event.
    finish?.();
  });
  await screen.findByRole("region", { name: "Latest computed result" });
  expect(JSON.parse(localStorage.getItem(storageKey)!).value.pending.request_id).toBe("newer-tab-run");
  await userEvent.click(screen.getByRole("button", { name: "Check original run" }));
  expect(fake.requests("POST", "/labs/hashmap/run")).toHaveLength(1);
  expect(JSON.parse(localStorage.getItem(storageKey)!).value.pending.request_id).toBe("newer-tab-run");
  view.unmount(); render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await screen.findByRole("button", { name: "Check original run" });
  expect((screen.getByLabelText("Your prediction") as HTMLInputElement).value).toBe("8");
});

it("preserves the exact lab and run identities in a debrief evidence link", async () => {
  const { fake, workspace } = setup();
  fake.debrief.evidence.push({ ref: { kind: "lab_run", id: "run/1" }, at: fake.now(), day: "2026-10-24", workspace_id: workspace.id, source: "lab", topic: "HashMap", topic_key: "hashmap", polarity: "strength", categories: ["lab:hashmap"], item: "l:run/1", label: "Your resize prediction", quote: "", note: "Predicted 7; computed 7." });
  render(<DebriefEvidence refs={[{ kind: "lab_run", id: "run/1" }]} text="A supported prediction" onClose={() => {}} />);
  const link = await screen.findByRole("link", { name: "Open cited lab result" });
  expect(link.getAttribute("href")).toBe(`/workspaces/${workspace.id}/practice?lab=hashmap&run=run%2F1`);
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});

it("names prediction units before the first run without revealing computed values", async () => {
  const { fake, workspace } = setup(); render(<LabsPanel workspaceId={workspace.id} labId="server-pool" />);
  await screen.findByRole("option", { name: "Server utilization (%)" });
  expect(screen.getByText(/Prediction unit: %/)).toBeTruthy();
  expect(screen.queryByRole("table", { name: "Computed outputs" })).toBeNull();
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});

it("groups choices by returned topic and copies only the returned static table", async () => {
  const { fake, workspace } = setup();
  const user = userEvent.setup();
  const copy = vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("Denied"));
  fake.labs.runs.push({ ...fake.labs.sample, id: "copy-run", workspace_id: workspace.id, table: "Exact returned static table" });
  render(<LabsPanel workspaceId={workspace.id} labId="hashmap" runId="copy-run" />);
  const result = await screen.findByRole("region", { name: "Cited lab result" });
  expect(screen.getAllByRole("group").length).toBeGreaterThan(0);
  await user.click(within(result).getByRole("button", { name: "Copy static result" }));
  expect(copy).toHaveBeenCalledWith("Exact returned static table");
  expect((within(result).getByRole("textbox", { name: "Static result for manual copying" }) as HTMLTextAreaElement).value).toBe("Exact returned static table");
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});

it("uses new catalogue labels and units before running instead of the recorded fallback", async () => {
  const { fake, workspace } = setup();
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    const response = await fake.fetch(url, init);
    if (String(url).endsWith("/labs")) {
      const data = await response.json();
      data.items = data.items.map((lab: { id: string }) => lab.id === "hashmap" ? { ...lab, outputs: { capacity: { label: "New catalogue capacity", unit: "buckets", type: "number" } } } : lab);
      return new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    return response;
  });
  render(<LabsPanel workspaceId={workspace.id} labId="hashmap" />);
  await screen.findByRole("option", { name: "New catalogue capacity (buckets)" });
  expect(screen.getByText(/Prediction unit: buckets/)).toBeTruthy();
  expect(fake.requests("POST", "/labs/")).toHaveLength(0);
});
