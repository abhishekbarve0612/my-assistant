import type {
  Job,
  StudyCoachData,
  StudyEmailStatus,
  StudyMilestone,
  StudySettings,
  StudySource,
  StudySubscription,
  StudyTrack,
  StudyVaultStatus,
  Weekday,
} from "./contracts";

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const error = (status: number, code: string, message: string) =>
  json({ code, message, retryable: false, details: {} }, status);
const weekdays: Weekday[] = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

export class FakeStudyCoach {
  vault: StudyVaultStatus = { initialized: false, unlocked: false, recovery_confirmed: false };
  recoveryKey = "";
  data: StudyCoachData = {
    version: 1,
    subscriptions: [],
    tracks: [],
    sources: [],
    milestones: [],
    checkins: [],
    discussion: [],
    deliveries: [],
    settings: {
      enabled: false,
      morning_time: "08:00",
      evening_time: "20:00",
      channels: { telegram: true, email: false },
      availability: Object.fromEntries(weekdays.map(day => [day, day === "sat" || day === "sun" ? 0 : 60])) as Record<Weekday, number>,
      recovery: { enabled: false, allowed: [], excluded: [] },
      email_address: null,
    },
  };
  email: StudyEmailStatus = { configured: true, state: "disconnected", address: null };
  jobs: Job[] = [];
  private id = 0;

  route(method: string, path: string, body: Record<string, unknown> | null): Response | null {
    if (!path.startsWith("/study-coach")) return null;
    const subpath = path.slice("/study-coach".length) || "/";
    const match = (pattern: RegExp) => subpath.match(pattern);
    let found: RegExpMatchArray | null;
    if (method === "GET" && subpath === "/") return json(this.vault);
    if (method === "POST" && subpath === "/vault") {
      if (!this.vault.initialized) {
        this.recoveryKey = "fake-study-recovery-key-000000000000";
        this.vault = { initialized: true, unlocked: true, recovery_confirmed: false, created_at: this.now() };
      }
      return json({ vault: this.vault, recovery_key: this.recoveryKey }, 201);
    }
    if (method === "POST" && subpath === "/vault/confirm-recovery") {
      if (body?.recovery_key !== this.recoveryKey) return error(422, "invalid", "That recovery key is not correct.");
      this.vault = { ...this.vault, unlocked: true, recovery_confirmed: true };
      return json(this.vault);
    }
    if (method === "POST" && subpath === "/vault/unlock") {
      if (body?.recovery_key !== this.recoveryKey) return error(422, "invalid", "That recovery key is not correct.");
      this.vault = { ...this.vault, unlocked: true, recovery_confirmed: true };
      return json(this.vault);
    }
    if (method === "DELETE" && subpath === "/vault") {
      this.vault = { initialized: false, unlocked: false, recovery_confirmed: false };
      this.data = { ...this.data, subscriptions: [], tracks: [], sources: [], milestones: [], checkins: [], discussion: [], deliveries: [] };
      return json({ deleted: true });
    }
    if (method === "POST" && subpath === "/vault/rotate-recovery") {
      if (!this.isOpen()) return error(423, "vault_locked", "Unlock your study vault first.");
      this.recoveryKey = `fake-study-recovery-key-${++this.id}-000000000000`;
      this.vault = { ...this.vault, recovery_confirmed: false };
      return json({ vault: this.vault, recovery_key: this.recoveryKey });
    }
    if (!this.isOpen()) return error(423, "vault_locked", "Unlock and confirm your study vault first.");

    if (method === "GET" && subpath === "/data") return json(this.data);
    if (method === "GET" && subpath === "/today") return json(this.today());
    if (method === "GET" && subpath === "/settings") return json(this.data.settings);
    if (method === "PATCH" && subpath === "/settings") {
      const { request_id: _requestId, ...changes } = body ?? {};
      this.data.settings = { ...this.data.settings, ...changes } as StudySettings;
      return json(this.data.settings);
    }
    if (method === "GET" && subpath === "/discussion") return json(this.data.discussion);
    if (method === "POST" && subpath === "/discuss") {
      const text = String(body?.text ?? "");
      this.data.discussion.push({ role: "user", text, created_at: this.now() });
      this.data.discussion.push({
        role: "assistant",
        text: "Template reply: let’s keep the next step small enough to fit your available time, then adjust it together.",
        wording: "template",
        created_at: this.now(),
      });
      return json({ reply: this.data.discussion.at(-1)!.text, wording: "template" });
    }
    if (method === "GET" && subpath === "/email") return json(this.email);
    if (method === "POST" && subpath === "/email/connect") {
      if (!this.email.configured) return error(422, "email_not_configured", "Gmail send is not configured on this server.");
      this.email = { ...this.email, state: "pending" };
      return json({ auth_url: "https://accounts.example.test/study-coach-oauth" });
    }
    if (method === "DELETE" && subpath === "/email") {
      this.email = { ...this.email, state: "disconnected", address: null };
      return json(this.email);
    }
    if (method === "GET" && subpath === "/deliveries") return json(this.data.deliveries);
    if ((found = match(/^\/deliveries\/([^/]+)\/retry$/)) && method === "POST") {
      const delivery = this.data.deliveries.find(item => item.id === decodeURIComponent(found![1]));
      if (!delivery || delivery.state !== "failed") return error(409, "delivery_not_retryable", "Only confirmed failures can be retried.");
      delivery.state = "dispatching";
      delivery.attempt += 1;
      delivery.updated_at = this.now();
      return json(delivery);
    }
    if (method === "POST" && subpath === "/subscriptions") {
      const subscription: StudySubscription = {
        id: this.nextId("sub"), name: String(body?.name ?? ""), provider: String(body?.provider ?? ""),
        subject: String(body?.subject ?? ""), expires_on: body?.expires_on ? String(body.expires_on) : null,
        url: body?.url ? String(body.url) : null, notes: body?.notes ? String(body.notes) : null,
        created_at: this.now(), updated_at: this.now(),
      };
      this.data.subscriptions.push(subscription);
      return json(subscription, 201);
    }
    if ((found = match(/^\/subscriptions\/([^/]+)$/))) {
      const subscription = this.data.subscriptions.find(item => item.id === decodeURIComponent(found![1]));
      if (!subscription) return error(404, "not_found", "That subscription was not found.");
      if (method === "DELETE") {
        this.data.subscriptions = this.data.subscriptions.filter(item => item.id !== subscription.id);
        for (const track of this.data.tracks) track.subscription_ids = track.subscription_ids.filter(id => id !== subscription.id);
        return json({ deleted: subscription.id });
      }
      if (method === "PATCH") {
        const { request_id: _requestId, ...changes } = body ?? {};
        Object.assign(subscription, changes, { updated_at: this.now() });
        return json(subscription);
      }
    }
    if (method === "POST" && subpath === "/tracks") {
      const track: StudyTrack = {
        id: this.nextId("track"), title: String(body?.title ?? ""), goal: String(body?.goal ?? ""),
        target_date: String(body?.target_date ?? ""), weekly_minutes: body?.weekly_minutes ? Number(body.weekly_minutes) : null,
        subscription_ids: Array.isArray(body?.subscription_ids) ? body.subscription_ids.map(String) : [],
        status: "active", revision: 1, created_at: this.now(), updated_at: this.now(),
      };
      this.data.tracks.push(track);
      return json(track, 201);
    }
    if ((found = match(/^\/tracks\/([^/]+)$/))) {
      const track = this.data.tracks.find(item => item.id === decodeURIComponent(found![1]));
      if (!track) return error(404, "not_found", "That track was not found.");
      if (method === "DELETE") {
        this.data.tracks = this.data.tracks.filter(item => item.id !== track.id);
        this.data.sources = this.data.sources.filter(item => item.track_id !== track.id);
        this.data.milestones = this.data.milestones.filter(item => item.track_id !== track.id);
        return json({ deleted: track.id });
      }
      if (method === "PATCH") {
        const { request_id: _requestId, ...changes } = body ?? {};
        Object.assign(track, changes, { revision: track.revision + 1, updated_at: this.now() });
        return json(track);
      }
    }
    if ((found = match(/^\/tracks\/([^/]+)\/sources\/([^/]+)$/))) {
      const trackId = decodeURIComponent(found[1]);
      const sourceId = decodeURIComponent(found[2]);
      const source = this.data.sources.find(item => item.track_id === trackId && item.id === sourceId);
      if (!source) return error(404, "not_found", "That captured page was not found.");
      if (method === "DELETE") {
        this.data.sources = this.data.sources.filter(item => item.id !== source.id);
        return json({ deleted: source.id });
      }
    }
    if ((found = match(/^\/tracks\/([^/]+)\/sources\/([^/]+)\/extract$/)) && method === "POST") {
      const trackId = decodeURIComponent(found[1]);
      const sourceId = decodeURIComponent(found[2]);
      const source = this.data.sources.find(item => item.track_id === trackId && item.id === sourceId);
      if (!source) return error(404, "not_found", "That captured page was not found.");
      const suggestion: StudyMilestone = {
        id: this.nextId("milestone"), track_id: trackId, title: `Review ${source.title}`,
        finish_condition: "Complete one clearly defined section and explain the key idea in your own words.",
        smaller_version: "Read one short section and note one question.", minutes: 30,
        target_date: null, source_id: source.id, quote: null, state: "proposed", created_at: this.now(), updated_at: this.now(),
      };
      this.data.milestones.push(suggestion);
      const job: Job = {
        id: this.nextId("job"), workspace_id: "", kind: "study.milestones.extract", state: "succeeded",
        attempts: 1, result: { count: 1 }, error: null, created_at: this.now(), updated_at: this.now(),
      };
      this.jobs.push(job);
      return json(job, 202);
    }
    if ((found = match(/^\/tracks\/([^/]+)\/milestones$/)) && method === "POST") {
      const trackId = decodeURIComponent(found[1]);
      if (!this.data.tracks.some(track => track.id === trackId)) return error(404, "not_found", "That track was not found.");
      const item: StudyMilestone = {
        id: this.nextId("milestone"), track_id: trackId, title: String(body?.title ?? ""),
        finish_condition: String(body?.finish_condition ?? ""), smaller_version: body?.smaller_version ? String(body.smaller_version) : null,
        minutes: Number(body?.minutes ?? 30), target_date: body?.target_date ? String(body.target_date) : null,
        source_id: body?.source_id ? String(body.source_id) : null, quote: body?.quote ? String(body.quote) : null,
        state: "accepted", created_at: this.now(), updated_at: this.now(),
      };
      this.data.milestones.push(item);
      return json(item, 201);
    }
    if ((found = match(/^\/milestones\/([^/]+)$/)) && method === "PATCH") {
      const item = this.data.milestones.find(milestone => milestone.id === decodeURIComponent(found![1]));
      if (!item) return error(404, "not_found", "That milestone was not found.");
      const { request_id: _requestId, ...changes } = body ?? {};
      Object.assign(item, changes, { updated_at: this.now() });
      return json(item);
    }
    if (method === "POST" && subpath === "/checkins") {
      const track = this.data.tracks.find(item => item.id === String(body?.track_id));
      if (!track) return error(404, "not_found", "That track was not found.");
      const checkin = {
        id: this.nextId("checkin"), local_date: String(body?.local_date ?? "2026-10-22"), track_id: track.id,
        milestone_id: body?.milestone_id ? String(body.milestone_id) : null,
        state: String(body?.state ?? "partial") as StudyCoachData["checkins"][number]["state"],
        note: body?.note ? String(body.note) : null,
        adjustment: body?.adjustment ? String(body.adjustment) as StudyCoachData["checkins"][number]["adjustment"] : null,
        created_at: this.now(),
      };
      this.data.checkins.push(checkin);
      const milestone = this.data.milestones.find(item => item.id === checkin.milestone_id);
      if (milestone) {
        if (checkin.state === "completed") milestone.state = "reported_complete";
        else if (checkin.adjustment === "drop") milestone.state = "dismissed";
        else if (["too_much", "blocked", "not_today"].includes(checkin.state) || ["shrink", "defer", "replace"].includes(checkin.adjustment ?? "")) milestone.state = "needs_review";
        milestone.updated_at = this.now();
      }
      if (checkin.adjustment === "pause") track.status = "paused";
      return json(checkin, 201);
    }
    if (method === "POST" && subpath === "/email/callback") return error(404, "not_found", "Callback route is browser-only.");
    if ((found = match(/^\/sources\/([^/]+)$/)) && method === "DELETE") {
      const sourceId = decodeURIComponent(found[1]);
      this.data.sources = this.data.sources.filter(item => item.id !== sourceId);
      return json({ deleted: sourceId });
    }
    return error(404, "not_found", `The fake API has no ${method} ${path}.`);
  }

  addCapture(trackId: string, title: string, url: string, characters: number): StudySource | null {
    if (!this.isOpen() || !this.data.tracks.some(track => track.id === trackId)) return null;
    const source: StudySource = {
      id: this.nextId("source"), track_id: trackId, title, url, selection: false,
      characters, captured_at: this.now(), state: "captured",
    };
    this.data.sources.push(source);
    return source;
  }

  private isOpen() {
    return this.vault.initialized && this.vault.unlocked && this.vault.recovery_confirmed;
  }

  private today() {
    const track = this.data.tracks.find(item => item.status === "active") ?? null;
    const milestone = track
      ? this.data.milestones.find(item => item.track_id === track.id && item.state === "accepted") ?? null
      : null;
    const checkin = track
      ? this.data.checkins.find(item => item.track_id === track.id && item.local_date === "2026-10-22") ?? null
      : null;
    return {
      local_date: "2026-10-22",
      track: track ? { id: track.id, title: track.title, goal: track.goal, target_date: track.target_date } : null,
      milestone: milestone ? { ...milestone, suggested_minutes: milestone.minutes, suggested_smaller_version: milestone.smaller_version } : null,
      available_minutes: track ? this.data.settings.availability.thu : 0,
      checkin,
      ...(!track ? { reason: "Create a track to begin planning study sessions." } : {}),
    };
  }

  private nextId(prefix: string) {
    return `${prefix}-${++this.id}`;
  }

  private now() {
    return new Date().toISOString();
  }
}
