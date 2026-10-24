import { afterEach, expect, it, vi } from "vitest";
import { getModelCatalog, getModelSettings } from "./models";
import { getVoiceStatus } from "./voice";
import { syncedModelVoice } from "./__fixtures__/syncedModelVoice";
import { syncedCosts } from "./__fixtures__/syncedCosts";
import { getCostReport } from "./costs";

afterEach(() => vi.unstubAllGlobals());
it("reads model responses captured from the actual synced FastAPI routes", async () => {
  vi.stubGlobal("fetch", async (input: string) => Response.json(input.endsWith("/models") ? syncedModelVoice.catalog : syncedModelVoice.model));
  expect((await getModelCatalog())[0]).toMatchObject({ id: "ollama-qwen3-8b", costKind: "local", ready: false });
  expect(await getModelSettings()).toMatchObject({ primary: null, effective: { id: "claude-sonnet" }, serving: null, stages: { background: { id: "claude-sonnet" } } });
});
it("reads the actual no-server voice fallback contract", async () => {
  vi.stubGlobal("fetch", async () => Response.json(syncedModelVoice.voice));
  expect(await getVoiceStatus()).toMatchObject({ settings: { enabled: false, auto_read: false, speed: 1 }, server: { configured: false, reachable: false, fallback: "browser", voices: [] } });
});
it("reads the actual recorded-cost contract without converting unpriced calls into free usage", async () => {
  vi.stubGlobal("fetch", async () => Response.json(syncedCosts));
  const report = await getCostReport(30);
  expect(report.total_usd).toBe("0.000003");
  expect(report.lines.find((line) => line.model === "unknown:fixture")).toMatchObject({ cost_usd: "0.00", unpriced_calls: 1 });
  expect(report.lines.find((line) => line.model === "local:fixture")).toMatchObject({ cost_usd: "0.00", unpriced_calls: 0 });
});
