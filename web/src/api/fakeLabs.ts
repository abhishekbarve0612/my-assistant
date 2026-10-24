import recorded from "./__fixtures__/labs-contract.json";
import type { Lab, LabInput, LabRun } from "./labs";
import type { FakeServer } from "./fake";
const json = (body: unknown, status = 200) => Response.json(body, { status });
export class FakeLabs {
  catalog: Lab[] = structuredClone(recorded.catalog.items) as unknown as Lab[];
  sample: LabRun = structuredClone(recorded.run) as LabRun;
  runs: LabRun[] = [];
  constructor(private readonly fake: FakeServer) {}
  route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null) {
    if (method === "GET" && path === "/labs") return json({ items: this.catalog });
    if (method === "GET" && path === "/labs/runs") return json({ items: this.runs.filter((r) => !query.get("lab_id") || r.lab_id === query.get("lab_id")).slice().reverse().slice(0, 200) });
    const id = decodeURIComponent(path.split("/")[2] ?? ""); const lab = this.catalog.find((l) => l.id === id);
    if (!lab) return json({ code: "not_found", message: "That lab isn't available." }, 404);
    if (method === "GET") return json(lab);
    if (id !== this.sample.lab_id) return json({ code: "invalid", message: "This preview has a saved result only for HashMap. Use the real server to compute this lab." }, 422);
    const input = body as unknown as LabInput;
    if (!this.fake.workspaces.some((w) => w.id === input.workspace_id)) return json({ code: "not_found", message: "That learning workspace isn't available." }, 404);
    return this.fake.once(body, "lab.run", { ...body, request_id: undefined }, 201, () => {
      const run: LabRun = { ...structuredClone(this.sample), id: this.fake.nextId("labrun"), workspace_id: input.workspace_id, params: { ...input.params }, created_at: this.fake.now(), demo: true, prediction: null };
      if (input.prediction) {
        const output = run.outputs.find((o) => o.key === input.prediction!.output)!; const actual = output.value as number; const gap = Math.abs(actual - input.prediction.value);
        run.prediction = { ...input.prediction, label: output.label, actual, verdict: gap <= Math.max(Math.abs(actual) * .1, .5) ? "right" : gap <= Math.abs(actual) * .25 ? "close" : "off", attempt_id: null };
      }
      this.runs.push(run); return run;
    });
  }
}
