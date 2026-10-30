// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import recorded from "../../api/__fixtures__/companion-contract.json";
import { NoteLearningPanel } from "./NoteLearningPanel";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("uses the exact earlier revision and toggles skim without extra requests", async () => {
  const calls: string[] = []; const user = userEvent.setup();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => { calls.push(url); return Response.json(url.includes("capabilities") ? { learning: true } : url.includes("learning-overlays") ? { ...recorded.overlays, items: [] } : recorded.skim); }));
  render(<NoteLearningPanel noteId="note" revisionId="earlier" />);
  const toggle = await screen.findByText("Skim this version"); const before = calls.length;
  await user.click(toggle); await user.click(toggle); await user.click(toggle);
  expect(calls).toHaveLength(before);
  expect(calls.filter(c => c.includes("revision_id"))).toHaveLength(2);
  expect(calls.filter(c => c.includes("revision_id")).every(c => c.endsWith("revision_id=earlier"))).toBe(true);
});
it("ignores a slow earlier revision after navigating to another version", async () => {
  let resolveOld: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.includes("capabilities")) return Response.json({ learning: true });
    if (url.includes("revision_id=old")) return new Promise<Response>(resolve => { resolveOld = resolve; });
    return Response.json(url.includes("learning-overlays") ? { ...recorded.overlays, items: [] } : { ...recorded.skim, summary: "New version summary" });
  }));
  const view = render(<NoteLearningPanel noteId="note" revisionId="old" />);
  await screen.findByText("Read with your learning companion");
  view.rerender(<NoteLearningPanel noteId="note" revisionId="new" />);
  await screen.findByText("New version summary");
  resolveOld?.(Response.json({ ...recorded.skim, summary: "Old response" }));
  expect(screen.queryByText("Old response")).toBeNull();
});
