/** Illustrative development catalog only; never used to populate live model choices. */
export class FakeModels {
  primary: string | null = null;
  items = [
    { id: "demo-everyday", label: "Everyday (example)", provider: "Demo", ready: true, cost_kind: "free" },
    { id: "demo-deep", label: "Deep work (example)", provider: "Demo", ready: true, cost_kind: "priced" },
    { id: "demo-local", label: "On this device (example)", provider: "Local", ready: false, cost_kind: "local" },
  ];

  route(method: string, path: string, body: Record<string, unknown> | null): Response | null {
    if (method === "GET" && path === "/models") return Response.json({ items: this.items });
    if (path !== "/settings/model") return null;
    if (method === "GET") return Response.json({ primary: this.primary });
    if (method !== "PUT") return Response.json({ code: "method_not_allowed", message: "Use PUT to change the model." }, { status: 405 });
    const primary = body?.primary;
    if (primary !== null && (typeof primary !== "string" || !this.items.some((item) => item.id === primary && item.ready))) {
      return Response.json({ code: "invalid_model", message: "Choose an available model or restore the configured default." }, { status: 422 });
    }
    this.primary = primary as string | null;
    return Response.json({ primary: this.primary });
  }
}
