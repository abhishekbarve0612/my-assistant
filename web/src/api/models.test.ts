import { afterEach, describe, expect, it, vi } from "vitest";
import { getModelCatalog, getModelSettings, setPrimaryModel } from "./models";

afterEach(() => vi.unstubAllGlobals());

describe("model settings boundary", () => {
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
