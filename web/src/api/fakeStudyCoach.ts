import type {
  Job,
  StudyCoachData,
  StudyDelivery,
  StudyDiscussionAction,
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
  rejectNextNote: { subject: string; body: string; failed: string[] } | null = null;
  heldNote: { requestId: string; trackId: string | null; subject: string; body: string; failed: string[] } | null = null;
  data: StudyCoachData = {
    version: 1,
    subscriptions: [],
    tracks: [],
    sources: [],
    practice_lists: [],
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
  replyToDiscussion?: (text: string) => { reply: string; actions?: StudyDiscussionAction[] };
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
      this.data = { ...this.data, subscriptions: [], tracks: [], sources: [], practice_lists: [], milestones: [], checkins: [], discussion: [], discussion_id: null, deliveries: [] };
      return json({ deleted: true });
    }
    if (method === "POST" && subpath === "/vault/rotate-recovery") {
      if (!this.isOpen()) return error(423, "vault_locked", "Unlock your study vault first.");
      this.recoveryKey = `fake-study-recovery-key-${++this.id}-000000000000`;
      this.vault = { ...this.vault, recovery_confirmed: false };
      return json({ vault: this.vault, recovery_key: this.recoveryKey });
    }
    if (!this.isOpen()) return error(423, "vault_locked", "Unlock and confirm your study vault first.");

    if (method === "GET" && subpath === "/data") return json({ ...this.data, practice_lists: this.data.practice_lists?.filter(
      list => list.track_id || list.discussion_id === (this.data.discussion_id ?? null),
    ) });
    if (method === "POST" && subpath === "/practice-lists") {
      if (typeof body?.text !== "string") return error(422, "invalid", "File and link import need the backend.");
      const names = body.text.split("\n").map(line => line.trim()).filter(Boolean);
      const list = {
        id: this.nextId("practice-list"), title: "Pasted practice list", url: null,
        track_id: typeof body.track_id === "string" ? body.track_id : null,
        discussion_id: typeof body.discussion_id === "string" ? body.discussion_id : null,
        problem_count: names.length,
        problems: names.map(title => ({ id: this.nextId("problem"), title, url: null, difficulty: null, topics: "" })),
      };
      (this.data.practice_lists ??= []).push(list);
      return json(list, 201);
    }
    if (method === "DELETE" && (found = match(/^\/practice-lists\/([^/]+)$/))) {
      this.data.practice_lists = this.data.practice_lists?.filter(list => list.id !== found?.[1]);
      return json({ deleted: found[1] });
    }
    if (method === "GET" && subpath === "/today") return json(this.today());
    if (method === "GET" && subpath === "/settings") return json(this.data.settings);
    if (method === "PATCH" && subpath === "/settings") {
      const { request_id: _requestId, ...changes } = body ?? {};
      this.data.settings = { ...this.data.settings, ...changes } as StudySettings;
      return json(this.data.settings);
    }
    if (method === "GET" && subpath === "/discussion") return json(this.data.discussion);
    if (method === "POST" && subpath === "/discussion/new") {
      const discussion_id = this.nextId("discussion");
      this.data = { ...this.data, discussion_id, discussion: [] };
      return json({ discussion_id });
    }
    if (method === "POST" && subpath === "/discuss") {
      if (!this.replyToDiscussion) return error(503, "model_not_configured", "Study Coach chat needs a live model.");
      const text = String(body?.text ?? "");
      const track_id = typeof body?.track_id === "string" ? body.track_id : null;
      const { reply, actions } = this.replyToDiscussion(text);
      this.data.discussion.push({ role: "user", text, track_id, created_at: this.now() });
      this.data.discussion.push({
        role: "assistant",
        text: reply,
        actions,
        track_id,
        wording: "model",
        created_at: this.now(),
      });
      return json({ reply, wording: "model", actions });
    }
    if (method === "POST" && subpath === "/start-coaching") {
      const draft = this.data.discussion.at(-1)?.direction_draft;
      if (draft && draft.id === body?.proposal_id) {
        if (!draft.track_id) {
          const response = this.route("POST", "/study-coach/tracks", draft);
          const track = this.data.tracks.at(-1);
          if (response?.ok && track) {
            this.data.discussion = this.data.discussion.map(message =>
              message.track_id ? message : { ...message, track_id: track.id });
            this.data.practice_lists = this.data.practice_lists?.map(list =>
              list.track_id || list.discussion_id !== (this.data.discussion_id ?? null)
                ? list : { ...list, track_id: track.id });
          }
          return response;
        }
        const track = this.data.tracks.find(item => item.id === draft.track_id);
        if (track) return this.route("PATCH", `/study-coach/tracks/${track.id}`, {
          title: draft.title, goal: draft.goal, pace: draft.pace, target_date: draft.target_date,
          weekly_minutes: draft.weekly_minutes, study_preferences: draft.study_preferences, status: "active",
        });
      }
      const track = this.data.tracks.find(item => item.id === body?.track_id);
      if (!track || !["paused", "replan_needed"].includes(track.status)) {
        return error(409, "conflict", "This study direction is no longer waiting to start.");
      }
      track.status = "active";
      delete track.awaiting_start;
      return json(track);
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
    if (method === "POST" && subpath === "/deliveries/send-now") {
      if (this.email.state !== "connected") return error(409, "conflict", "Connect Gmail first.");
      const track_id = typeof body?.track_id === "string" ? body.track_id : null;
      if (track_id && !this.data.tracks.some(item => item.id === track_id)) {
        return error(404, "not_found", "That study track was not found.");
      }
      if (this.rejectNextNote) {
        const requestId = String(body?.request_id ?? "");
        this.heldNote = { requestId, trackId: track_id, ...this.rejectNextNote };
        this.rejectNextNote = null;
        return json({
          code: "output_rejected", retryable: true,
          message: "The coach's checks still found a problem after one rewrite, so nothing was sent. Read the draft, then send it anyway or try again.",
          details: {
            held_request_id: requestId, subject: this.heldNote.subject, body: this.heldNote.body,
            failed: this.heldNote.failed, revision: "",
          },
        }, 400);
      }
      const delivery = {
        id: this.nextId("delivery"), track_id, channel: "email", kind: "on_demand",
        local_date: this.now().slice(0, 10), state: "sent", attempt: 1, subject: "A study note for you",
        body: "A quick note about your study goal.", recipient: this.email.address, provider_ref: "demo",
        error: null, created_at: this.now(), updated_at: this.now(),
      } as const;
      this.data.deliveries.push(delivery);
      return json(delivery);
    }
    if ((found = match(/^\/deliveries\/held\/([^/]+)\/send$/)) && method === "POST") {
      const held = this.heldNote;
      if (!held || held.requestId !== decodeURIComponent(found[1])) {
        return error(404, "not_found", "That draft is no longer held. Request a fresh note.");
      }
      const delivery: StudyDelivery = {
        id: this.nextId("delivery"), track_id: held.trackId, channel: "email", kind: "on_demand",
        local_date: this.now().slice(0, 10), state: "sent", attempt: 1, subject: held.subject,
        body: held.body, recipient: this.email.address, provider_ref: "demo", error: null,
        created_at: this.now(), updated_at: this.now(),
        authorship: { trace_id: `send-now:${held.requestId}`, models: { study_teacher: "demo" }, sent_despite: held.failed },
      };
      this.data.deliveries.push(delivery);
      this.heldNote = null;
      return json(delivery);
    }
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
        target_date: body?.target_date ? String(body.target_date) : null, weekly_minutes: body?.weekly_minutes ? Number(body.weekly_minutes) : null,
        pace: body?.pace as StudyTrack["pace"], tone: body?.tone as StudyTrack["tone"],
        study_preferences: typeof body?.study_preferences === "string" ? body.study_preferences : null,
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
      ? this.data.milestones.find(item => item.track_id === track.id && ["accepted", "proposed"].includes(item.state)) ?? null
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
