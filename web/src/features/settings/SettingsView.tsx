import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  ApiError, addSourceFolder, connectCalendar, disconnectCalendar, getBudgets, getCalendar, getSettings, getUsage,
  getPushStatus, listSourceFolders, newRequestId, patchBudgets, patchSettings, removeSourceFolder, sendTestPush,
} from "../../api/client";
import type { Budgets, CalendarStatus, DeliverySettings, Health, PushStatus, SourceFolder, UsageDay, Voice } from "../../api/contracts";
import { PushSetupError, currentSubscription, pushSupport, turnOff, turnOn } from "../../pwa/push";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { DIRECTNESS, LANGUAGES } from "../me/Onboarding";
import { CaptureSettings } from "./CaptureSettings";
import { MailSettings } from "./MailSettings";
import { ResearchSettings } from "./ResearchSettings";
import { UsageTraces } from "./UsageTraces";

const INITIATIVE = [
  { id: "on_request" as const, label: "Only when I ask", description: "No proposals unless you request them." },
  { id: "within_goals" as const, label: "Within my goals", description: "May propose commissions and drafts for active goals. The default." },
];
const DETAIL = [
  { id: "brief" as const, label: "Brief", description: "Short answers; ask for more. The default." },
  { id: "balanced" as const, label: "Balanced", description: "A little more context and one example." },
  { id: "deep" as const, label: "Deep", description: "Thorough explanations." },
];
const USD = /^\d{1,6}(\.\d{1,6})?$/;

/** A section whose route isn't installed yet says so instead of failing. */

/** Optional tones on top of directness. They never change how evidence is checked. */
const VOICES: { id: Voice; label: string; description: string }[] = [
  { id: "plain", label: "Plain", description: "No particular character. The default." },
  { id: "senior_engineer", label: "Senior engineer", description: "Calm and practical, like pairing with a colleague." },
  { id: "coach", label: "Coach", description: "Encouraging and short, pointing at the next rep." },
  { id: "socratic", label: "Socratic", description: "Asks a good question before explaining." },
  { id: "dry_humour", label: "Dry humour", description: "A little wit now and then, never at your expense." },
];

export function SettingsView({ providerMode }: { providerMode: Health["provider_mode"] }) {
  return <section className="page settings">
    <header className="page-header"><h1>Settings</h1><p>Changes apply from your next message. They never delete history.</p></header>
    <nav className="settings-nav" aria-label="Settings sections">
      <a href="#settings-how-the-assistant-talks-to-you">Preferences</a><a href="#settings-spending">Spending</a>
      <a href="#settings-source-folders">Source folders</a><a href="#settings-phone-notifications">Notifications</a>
      <a href="#settings-google-calendar">Calendar</a><a href="#settings-gmail">Gmail</a>
      <a href="#settings-capture-from-the-browser">Capture</a><a href="#settings-web-research">Web research</a>
    </nav>
    <DeliverySection />
    <SpendingSection providerMode={providerMode} />
    <Section title="Web research" intro="Tutor and coach replies may look things up on the web, at most two searches and three pages a reply."><ResearchSettings /></Section>
    <SourceFoldersSection />
    <PhoneNotificationsSection />
    <CalendarSection />
    <Section title="Gmail" intro="Bills, renewals, interviews and deadlines from one Gmail label become suggested to-dos. Only what was found is kept (with the line it came from), never the email itself."><MailSettings /></Section>
    <Section title="Capture from the browser" intro="A bookmarklet saves the page you're reading, or the text you selected, into a workspace as a source. Each browser gets its own capture key, which you can revoke here."><CaptureSettings /></Section>
  </section>;
}

function Section({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  const id = `settings-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return <section className="settings-section" aria-labelledby={id}>
    <h2 id={id}>{title}</h2>
    {intro && <p className="section-intro">{intro}</p>}
    {children}
  </section>;
}

function DeliverySection() {
  const [settings, setSettings] = useState<DeliverySettings | null>(null);
  const [status, setStatus] = useState("");
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [saving, setSaving] = useState(false);
  const zones = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];

  const load = useCallback(async () => {
    setNotice(null);
    try { setSettings(await getSettings()); }
    catch (error) { setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load settings.", action: { label: "Retry", run: () => void load() } }); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const change = async (patch: Partial<DeliverySettings>) => {
    if (!settings || saving) return;
    setSaving(true); setStatus("Saving…"); setNotice(null);
    try {
      setSettings(await patchSettings(patch));
      setStatus("Saved.");
    } catch (error) {
      setStatus("");
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't save that preference. Nothing changed." });
    } finally { setSaving(false); }
  };

  return <Section title="How the assistant talks to you" intro="Delivery preferences, shared by Tutor, Coach, Mentor, and Thinking partner. The interviewer keeps a neutral voice.">
    <Notice notice={notice} />
    {!settings && !notice && <Loading />}
    {settings && <>
      <ChoiceCards legend="Directness" name="directness" options={DIRECTNESS} value={settings.directness} disabled={saving} onChange={(directness) => void change({ directness })} />
      <ChoiceCards legend="Initiative" name="initiative" options={INITIATIVE} value={settings.initiative} disabled={saving} onChange={(initiative) => void change({ initiative })} />
      <ChoiceCards legend="Detail" name="detail" options={DETAIL} value={settings.detail} disabled={saving} onChange={(detail) => void change({ detail })} />
      <ChoiceCards legend="Language" name="language" options={LANGUAGES} value={settings.language} disabled={saving} onChange={(language) => void change({ language })} />
      <ChoiceCards legend="Voice" name="voice" options={VOICES} value={settings.voice ?? "plain"} disabled={saving} onChange={(voice) => void change({ voice })} />
      <Field label="Time zone" hint="Used for Today, daily limits, and reminders.">
        {zones.length
          ? <select value={settings.timezone} disabled={saving} onChange={(event) => void change({ timezone: event.target.value })}>
            {!zones.includes(settings.timezone) && <option value={settings.timezone}>{settings.timezone}</option>}
            {zones.map((zone) => <option key={zone} value={zone}>{zone}</option>)}
          </select>
          : <input defaultValue={settings.timezone} disabled={saving} onBlur={(event) => event.target.value !== settings.timezone && void change({ timezone: event.target.value })} />}
      </Field>
      <p className="save-status" role="status">{status}</p>
    </>}
  </Section>;
}

function SpendingSection({ providerMode }: { providerMode: Health["provider_mode"] }) {
  const [budgets, setBudgets] = useState<Budgets | null>(null);
  const [usage, setUsage] = useState<UsageDay | null>(null);
  const [form, setForm] = useState({ session: "", day: "" });
  const [errors, setErrors] = useState<{ session?: string; day?: string }>({});
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [requestId, setRequestId] = useState(newRequestId);

  const load = useCallback(async () => {
    setNotice(null);
    try {
      const [limits, today] = await Promise.all([getBudgets(), getUsage()]);
      setBudgets(limits); setUsage(today);
      setForm({ session: limits.session_limit_usd ?? "", day: limits.day_limit_usd ?? "" });
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load spending.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const edit = (key: "session" | "day", value: string) => { setForm((previous) => ({ ...previous, [key]: value })); setRequestId(newRequestId()); setStatus(""); };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next: typeof errors = {};
    for (const key of ["session", "day"] as const) {
      if (!USD.test(form[key]) || Number(form[key]) <= 0) next[key] = "An amount in USD above zero, like 0.50.";
    }
    setErrors(next);
    if (Object.keys(next).length || busy) return;
    setBusy(true); setNotice(null);
    try {
      setBudgets(await patchBudgets({ session_limit_usd: form.session, day_limit_usd: form.day }, requestId));
      setRequestId(newRequestId());
      setStatus("Limits saved.");
      setUsage(await getUsage());
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't save the limits. Nothing changed." });
    } finally { setBusy(false); }
  };

  return <Section title="Spending" intro={<>Paid model calls need both limits. The assistant reserves a cost bound before each call and stops at the first limit reached.
    {providerMode === "demo" && " It's in demo mode now, so replies are free placeholders."}</>}>
    <Notice notice={notice} />
    {!budgets && !notice && <Loading />}
    {budgets && <form className="settings-form" onSubmit={submit} noValidate>
      {!budgets.day_limit_usd && <p className="callout">No spending limit is set, so paid replies are off.</p>}
      <div className="field-row">
        <Field label="Per study session (USD)" error={errors.session} hint="A session ends after 30 idle minutes.">
          <input inputMode="decimal" placeholder="0.50" value={form.session} onChange={(e) => edit("session", e.target.value.trim())} />
        </Field>
        <Field label="Per day (USD)" error={errors.day} hint="Resets at local midnight.">
          <input inputMode="decimal" placeholder="1.00" value={form.day} onChange={(e) => edit("day", e.target.value.trim())} />
        </Field>
      </div>
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy}>Save limits</Button><span className="save-status" role="status">{status}</span></div>
    </form>}
    {usage && <dl className="usage-facts" aria-label="Today's spending">
      <div><dt>Spent today</dt><dd>${usage.committed_usd}</dd></div>
      <div><dt>Held for running work</dt><dd>${usage.held_usd}</dd></div>
      {usage.missing_usage_count > 0 && <div><dt>Not fully reported</dt><dd>{usage.missing_usage_count} call{usage.missing_usage_count === 1 ? "" : "s"}</dd></div>}
      <div><dt>Prices as of</dt><dd><a href={usage.price_source} target="_blank" rel="noreferrer">{usage.price_as_of}</a></dd></div>
    </dl>}
    {!!usage?.discrepancies.length && <Notice notice={{ message: `A provider reported more usage than was reserved (${usage.discrepancies.map((d) => `$${d.overage_usd}`).join(", ")}). Paid calls are paused until this is reviewed.` }} />}
    <UsageTraces />
  </Section>;
}

function SourceFoldersSection() {
  const [folders, setFolders] = useState<SourceFolder[] | null>(null);
  const [path, setPath] = useState("");
  const [kind, setKind] = useState<SourceFolder["kind"]>("web_notes");
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);

  const load = useCallback(async () => {
    try { setFolders(await listSourceFolders()); }
    catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load source folders.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (!path.trim() || busy) return;
    setBusy("add"); setNotice(null);
    try {
      const folder = await addSourceFolder(path.trim(), kind);
      setFolders((previous) => [...(previous ?? []), folder]);
      setPath("");
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't add that folder." });
    } finally { setBusy(null); }
  };

  const remove = async (folder: SourceFolder) => {
    setBusy(folder.id); setNotice(null);
    try {
      await removeSourceFolder(folder.id);
      setFolders((previous) => previous?.filter((f) => f.id !== folder.id) ?? null);
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't remove that folder." });
    } finally { setBusy(null); }
  };

  return <Section title="Source folders" intro="Folders on this Mac the assistant reads, and never writes. Edits you make there show up within a few minutes.">
    <Notice notice={notice} />
    {folders === null && !notice && <Loading />}
    {!!folders?.length && <ul className="folder-list">
      {folders.map((folder) => <li key={folder.id}>
        <div><code>{folder.path}</code>
          <small>{folder.kind === "web_notes" ? "Web Notes library" : "Plain folder"} · {folderStatus(folder)}</small></div>
        <Button type="button" variant="outline" busy={busy === folder.id} disabled={busy !== null} onClick={() => void remove(folder)} aria-label={`Remove ${folder.path}`}>Remove</Button>
      </li>)}
    </ul>}
    {folders?.length === 0 && <p className="muted">No folders yet. Add your Web Notes library first.</p>}
    {folders && <form className="settings-form" onSubmit={add}>
      <div className="field-row">
        <Field label="Folder path"><input placeholder="/Users/you/learning/notes/web" value={path} onChange={(e) => setPath(e.target.value)} /></Field>
        <Field label="Kind"><select value={kind} onChange={(e) => setKind(e.target.value as SourceFolder["kind"])}>
          <option value="web_notes">Web Notes library</option>
          <option value="plain">Plain folder</option>
        </select></Field>
      </div>
      <div className="form-actions"><Button type="submit" variant="outline" busy={busy === "add"} disabled={!path.trim() || busy !== null}>Add folder</Button></div>
    </form>}
  </Section>;
}

function folderStatus(folder: SourceFolder): string {
  if (folder.status === "scanning") return "Scanning…";
  if (folder.status === "unavailable") return "Can't be read right now";
  const report = folder.last_report;
  if (!report) return "Waiting for first scan";
  const skipped = report.skipped.length ? `, ${report.skipped.length} skipped` : "";
  return `Last scan: ${report.added} added, ${report.changed} changed, ${report.removed} removed${skipped}`;
}

function CalendarSection() {
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);

  const load = useCallback(async () => {
    try { setCalendar(await getCalendar()); }
    catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load the calendar connection.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const connect = async () => {
    setBusy(true); setNotice(null);
    try {
      const { auth_url } = await connectCalendar();
      window.open(auth_url, "_blank", "noopener");
      setNotice({ message: "Finish connecting in the new tab, then come back here." });
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't start connecting." });
    } finally { setBusy(false); }
  };

  const disconnect = async () => {
    setBusy(true); setNotice(null);
    try { setCalendar(await disconnectCalendar()); }
    catch (error) { setNotice({ message: error instanceof ApiError ? error.message : "Couldn't disconnect." }); }
    finally { setBusy(false); }
  };

  return <Section title="Google Calendar" intro="Reminders and to-do times go into a separate “Assistant” calendar, so they reach your phone. The assistant reads and writes only that calendar.">
    <Notice notice={notice} tone="info" />
    {calendar && (calendar.connected
      ? <div className="form-actions"><p>Connected to <strong>{calendar.calendar_name ?? "Assistant"}</strong>.</p>
        <Button type="button" variant="outline" busy={busy} onClick={() => void disconnect()}>Disconnect</Button></div>
      : <div className="form-actions"><p className="muted">Not connected.</p>
        <Button type="button" variant="outline" busy={busy} onClick={() => void connect()}>Connect Google Calendar</Button></div>)}
  </Section>;
}

function PhoneNotificationsSection() {
  const support = pushSupport();
  const [status, setStatus] = useState<PushStatus | null>(null);
  const [subscription, setSubscription] = useState<PushSubscription | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);

  const load = useCallback(async () => {
    try {
      const loaded = await getPushStatus();
      setStatus(loaded);
      if (support === "supported") setSubscription(await currentSubscription(loaded.public_key));
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load notification settings.", action: { label: "Retry", run: () => void load() } });
    }
  }, [support]);
  useEffect(() => { void load(); }, [load]);

  const run = async (step: () => Promise<string | void>) => {
    setBusy(true); setNotice(null);
    try {
      const message = await step();
      if (message) setNotice({ message });
      await load();
    } catch (error) {
      setNotice({ message: error instanceof ApiError || error instanceof PushSetupError ? error.message : "Couldn't change notifications on this device." });
    } finally { setBusy(false); }
  };

  const test = async () => {
    const result = await sendTestPush();
    return result.sent ? `Sent to ${result.sent} ${result.sent === 1 ? "device" : "devices"}.` : "No device has notifications on.";
  };

  const others = status ? status.devices - (subscription ? 1 : 0) : 0;
  return <Section title="Phone notifications" intro="Reminders and the evening summary arrive on devices that turn notifications on. They work while the Mac is awake; Google Calendar covers the times it sleeps.">
    <Notice notice={notice} tone="info" />
    {support === "needs-install" && <p className="muted">On iPhone, first add this app to the Home Screen (Share, then Add to Home Screen), open it from there, and come back to this page.</p>}
    {support === "unsupported" && <p className="muted">This browser can't receive notifications.</p>}
    {support === "supported" && status && (subscription
      ? <div className="form-actions"><p>On for this device.</p>
        <Button type="button" variant="outline" busy={busy} onClick={() => void run(test)}>Send a test</Button>
        <Button type="button" variant="outline" busy={busy} onClick={() => void run(() => turnOff(subscription))}>Turn off on this device</Button></div>
      : <div className="form-actions"><p className="muted">Off for this device.</p>
        <Button type="button" variant="outline" busy={busy} onClick={() => void run(() => turnOn(status.public_key))}>Turn on for this device</Button></div>)}
    {status && others > 0 && <p className="muted">{others === 1 ? "1 other device has" : `${others} other devices have`} notifications on.</p>}
  </Section>;
}
