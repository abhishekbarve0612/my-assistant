// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import recorded from "./__fixtures__/labs-contract.json";
import { getLab, listLabs, listLabRuns, runLab } from "./labs";
import labels from "./labOutputLabels.json";
afterEach(() => vi.unstubAllGlobals());
it("reads real catalog and stored run shapes", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => Response.json(String(input).includes("/runs?") ? recorded.runs : String(input).endsWith("/labs/hashmap") ? recorded.lab : recorded.catalog));
  expect((await listLabs()).length).toBe(10);
  expect((await getLab("hashmap")).predictable).toContain("resizes");
  expect((await listLabRuns("hashmap"))[0].prediction?.actual).toBe(7);
  expect(recorded.run.id).toBe(recorded.replay.id);
  expect(labels).toEqual(recorded.output_labels);
});
it("keeps retry explicit and preserves the sealed receipt payload", async () => {
  const fetcher = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => { throw new TypeError("lost response"); }); vi.stubGlobal("fetch", fetcher);
  const input = { request_id: "same", workspace_id: "w", params: {}, prediction: { output: "resizes", value: 6 } };
  await expect(runLab("hash/map", input)).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0][0]).toBe("/api/v1/labs/hash%2Fmap/run");
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual(input);
});
