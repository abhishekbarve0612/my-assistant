// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { addPracticeWish, listPracticeWishes, setPracticeWishState } from "../../../api/projectPractice";
afterEach(() => vi.unstubAllGlobals());
it("uses the actual wish routes and PUT state contract", async () => {
  const fetcher = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => Response.json({ items: [] })); vi.stubGlobal("fetch", fetcher);
  await listPracticeWishes(); await addPracticeWish({ text: "Queue practice" }); await setPracticeWishState("wish/id", "dropped");
  expect(fetcher.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([["/api/v1/practice/wishes", "GET"], ["/api/v1/practice/wishes", "POST"], ["/api/v1/practice/wishes/wish%2Fid", "PUT"]]);
  expect(JSON.parse(String(fetcher.mock.calls[2][1]?.body))).toEqual({ state: "dropped" });
});
it("never automatically replays wish mutations after a lost response", async () => {
  const fetcher = vi.fn(async () => { throw new TypeError("lost response"); }); vi.stubGlobal("fetch", fetcher);
  await expect(addPracticeWish({ text: "Queue practice" })).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
  await expect(setPracticeWishState("wish", "done")).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(2);
});
