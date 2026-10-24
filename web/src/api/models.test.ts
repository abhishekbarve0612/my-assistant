import { afterEach, describe, expect, it, vi } from "vitest";
import { getModelCatalog, getModelSettings, setPrimaryModel } from "./models";

afterEach(() => vi.unstubAllGlobals());

describe("model settings boundary", () => {
  it("reads the synced nested primary selection and actual serving model", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ mode: "live", primary: {
      chosen: null, default: "claude-sonnet", serving: "claude-haiku-5-5",
      model: { id: "claude-sonnet", label: "Claude Sonnet", available: false, tier: "premium", tools: true, price: null },
      fallback: { id: "claude-haiku", label: "Claude Haiku", available: true, tier: "premium", tools: true },
    }, stages: { background: null, light: null, policies: {} } })));
    expect(await getModelSettings()).toMatchObject({ primary: null, defaultPrimary: "claude-sonnet", serving: "claude-haiku-5-5", effective: { id: "claude-sonnet", ready: false }, fallback: { id: "claude-haiku" } });
  });

  it("uses tier, local, price and provider availability from the actual catalog", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ mode: "live", models: [
      { id: "local", label: "Local", tier: "free", provider: "ollama", provider_name: "Ollama (local)", local: true, available: false, unavailable_reason: "Pull the model first.", tools: true, price: { input_usd_per_mtok: "0", output_usd_per_mtok: "0" } },
      { id: "paid", tier: "premium", available: true, tools: false, price: { input_usd_per_mtok: "0.10", output_usd_per_mtok: "0.50" } },
      { id: "unpriced", tier: "premium", available: true, price: null },
    ] })));
    expect(await getModelCatalog()).toMatchObject([
      { id: "local", costKind: "local", provider: "Ollama (local)", ready: false, unavailableReason: "Pull the model first.", tools: true },
      { id: "paid", costKind: "priced", tools: false, price: { input: "0.10", output: "0.50" } },
      { id: "unpriced", costKind: "unpriced" },
    ]);
  });

  it("reads catalog identities without inventing readiness or pricing", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ items: [
      { id: "primary-a", label: "Everyday", provider: "example", ready: true, cost_kind: "free" },
      { id: "primary-b" },
    ] })));
    const models = await getModelCatalog();
    expect(models[0]).toMatchObject({ id: "primary-a", label: "Everyday", ready: true, costKind: "free" });
    expect(models[1]).toMatchObject({ label: "primary-b", ready: null, costKind: null });
  });

  it("rejects an unrecognized catalog instead of presenting an empty one", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ unexpected: [] })));
    await expect(getModelCatalog()).rejects.toMatchObject({ code: "model_contract" });
  });

  it("does not mistake missing primary settings for the configured default", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({})));
    await expect(getModelSettings()).rejects.toMatchObject({ code: "model_contract" });
  });

  it("sends the documented absolute PUT, without adding a paid connection test", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetcher);
    await setPrimaryModel(null);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith("/api/v1/settings/model", expect.objectContaining({
      method: "PUT", body: JSON.stringify({ primary: null }),
      headers: expect.objectContaining({ "X-Assistant-Request": "1" }),
    }));
  });

  it("treats an unreadable successful save response as unconfirmed", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 200 })));
    await expect(setPrimaryModel("daily")).rejects.toMatchObject({ code: "model_save_unconfirmed" });
  });

  it("rejects duplicate catalog identities", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json([{ id: "daily" }, { id: "daily" }])));
    await expect(getModelCatalog()).rejects.toMatchObject({ code: "model_contract" });
  });
});
