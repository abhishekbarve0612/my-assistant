import type { Backups } from "./backups";
import type { Connection, Connections } from "./connections";

/** Connections health for previews and tests. */
export class FakeConnections {
  mode: Connections["mode"] = "demo";
  items: Connection[] = [
    { key: "chat_model", label: "Chat model", state: "off", summary: "Demo mode: replies are placeholders.", last_ok_at: null, last_error_at: null, last_error: null, fix: "Set ASSISTANT_PROVIDER_MODE=live and choose a model (setup step 3).", link: "/settings#settings-models", testable: false },
    { key: "jobs", label: "Background work", state: "ok", summary: "Background jobs are finishing.", last_ok_at: "2026-10-26T09:00:00+00:00", last_error_at: null, last_error: null, fix: null, link: "/settings#settings-models", testable: false },
    { key: "speech", label: "Voice (speech server)", state: "untested", summary: "At http://127.0.0.1:8880/v1.", last_ok_at: null, last_error_at: null, last_error: null, fix: "Start it: `mlx_audio.server --host 127.0.0.1 --port 8880`.", link: "/settings#settings-voice", testable: true },
    { key: "telegram", label: "Telegram", state: "off", summary: "No bot token set.", last_ok_at: null, last_error_at: null, last_error: null, fix: "Setup step 11: ASSISTANT_TELEGRAM_BOT_TOKEN from @BotFather.", link: null, testable: false },
  ];
  testResult: { ok: boolean; error: string | null } = { ok: true, error: null };
  backups: Backups = { enabled: true, folder: "/Users/you/assistant-data/backups", hour: 3, keep: 14, count: 0, last_at: null, last_file: null, last_size: null, last_error: null, last_error_at: null };
  backupError: string | null = null;
  route(method: string, path: string): Response | null {
    if (path === "/maintenance/backups" && method === "GET") return Response.json(this.backups);
    if (path === "/maintenance/backups" && method === "POST") {
      const now = new Date().toISOString();
      this.backups = this.backupError ? { ...this.backups, last_error: this.backupError, last_error_at: now }
        : { ...this.backups, count: Math.min(this.backups.keep, this.backups.count + 1), last_at: now, last_file: `nightly-${now}.zip`, last_size: 4_200_000, last_error: null, last_error_at: null };
      return Response.json(this.backups);
    }
    if (method === "GET" && path === "/connections") return Response.json({ mode: this.mode, problems: this.items.filter((i) => i.state === "problem").length, connections: this.items });
    const test = method === "POST" ? path.match(/^\/connections\/([^/]+)\/test$/) : null;
    if (test) {
      const item = this.items.find((i) => i.key === test[1]);
      if (!item) return Response.json({ code: "not_found", message: "Unknown connection." }, { status: 404 });
      const now = new Date().toISOString();
      Object.assign(item, this.testResult.ok ? { state: "ok", last_ok_at: now } : { state: "problem", last_error_at: now, last_error: this.testResult.error });
      return Response.json({ ...item, tested: this.testResult });
    }
    return null;
  }
}
