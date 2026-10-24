// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { debriefFeedback, runDebrief, saveDebriefSettings } from "./debrief";
afterEach(() => vi.unstubAllGlobals());

it("never replays debrief feedback, settings or paid owner runs on a lost response", async () => {
  const fetcher = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => { throw new TypeError("lost response"); });
  vi.stubGlobal("fetch", fetcher);
  await expect(debriefFeedback("a/b", "too_soft")).rejects.toThrow();
  await expect(runDebrief()).rejects.toThrow();
  await expect(saveDebriefSettings({ max_tasks: 1 })).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(3);
  expect(fetcher.mock.calls[0][0]).toBe("/api/v1/debriefs/a%2Fb/feedback");
});
