// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import recorded from "./__fixtures__/debrief-contract.json";
import { getDebrief, getTodayDebrief, listDebriefEvidence, listDebriefs } from "./debrief";
import { DebriefCard } from "../features/debrief/DebriefCard";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });
it("renders actual debrief strengths, findings, evidence refs and task placement", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/evidence/")) return Response.json({detail:"Not Found"},{status:404});
    return Response.json(url.includes("/evidence?") ? recorded.evidence : url.endsWith("/debriefs/today") ? recorded.today : recorded.ready);
  });
  const d = await getTodayDebrief(); if (!d) throw new Error("Expected recorded daily debrief");
  render(<DebriefCard record={d} onChange={vi.fn()} />);
  expect(screen.getByRole("heading", { name: "Yesterday, looked over" })).toBeTruthy();
  expect(screen.getByText(/2 sessions ·/)).toBeTruthy();
  expect(screen.getByText(/in your day plan/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: d.went_well[0].text }));
  const drawer = screen.getByRole("dialog", { name: "Debrief evidence" });
  expect(await within(drawer).findByText(d.went_well[0].quote)).toBeTruthy();
  expect((await listDebriefEvidence()).some((e) => e.ref.id === d.went_well[0].ref.id && e.ref.kind === d.went_well[0].ref.kind)).toBe(true);
  expect(recorded.actions.items[0].state).toBe("suggested");
  expect(recorded.plan.items.some((i) => i.action_id === recorded.actions.items[0].id)).toBe(true);
});
it("reads real writing, history and dismissed shapes without generating anything", async () => {
  const fetcher = vi.fn(async (url: RequestInfo | URL) => Response.json(String(url).includes("?limit=") ? recorded.history : recorded.writing));
  vi.stubGlobal("fetch", fetcher);
  expect((await getDebrief(recorded.writing.id)).state).toBe("writing");
  const history = await listDebriefs(); expect(history[0].went_well).toBe(recorded.ready.went_well.length);
  expect(typeof history[0].noticed).toBe("number");
  expect(fetcher.mock.calls).toHaveLength(2);
  expect(recorded.dismissed.state).toBe("dismissed");
  expect(recorded.owner_run.tasks).toEqual([]);
});
