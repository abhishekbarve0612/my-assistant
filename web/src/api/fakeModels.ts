/** Illustrative development catalog only; never used to populate live model choices. */
export class FakeModels {
  primary: string | null = null;
  items = [
    { id: "demo-everyday", label: "Everyday (example)", provider: "demo", provider_name: "Demo", available: true, tier: "free", local: false, tools: true, unavailable_reason: null, price: { input_usd_per_mtok: "0", output_usd_per_mtok: "0" } },
    { id: "demo-deep", label: "Deep work (example)", provider: "demo", provider_name: "Demo", available: true, tier: "premium", local: false, tools: false, unavailable_reason: null, price: { input_usd_per_mtok: "0.10", output_usd_per_mtok: "0.50" } },
    { id: "demo-local", label: "On this device (example)", provider: "ollama", provider_name: "Local", available: false, tier: "free", local: true, tools: true, unavailable_reason: "Start the local model server and pull this model.", price: { input_usd_per_mtok: "0", output_usd_per_mtok: "0" } },
  ];
  state() {
    return { mode: "demo", primary: { chosen: this.primary, default: "demo-everyday", model: this.items.find((item) => item.id === (this.primary ?? "demo-everyday")), serving: null, fallback: null }, stages: { background: this.items[0], light: this.items[0], policies: {} } };
  }

  route(method: string, path: string, body: Record<string, unknown> | null): Response | null {
    if (method === "GET" && path === "/models") return Response.json({ mode: "demo", models: this.items });
    if (path !== "/settings/model") return null;
    if (method === "GET") return Response.json(this.state());
    if (method !== "PUT") return Response.json({ code: "method_not_allowed", message: "Use PUT to change the model." }, { status: 405 });
    const primary = body?.primary;
    if (primary !== null && (typeof primary !== "string" || !this.items.some((item) => item.id === primary && item.available))) {
      return Response.json({ code: "invalid_model", message: "Choose an available model or restore the configured default." }, { status: 422 });
    }
    this.primary = primary as string | null;
    return Response.json(this.state());
  }
}
