import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  ApiError, addSourceFolder, connectCalendar, disconnectCalendar, getCalendar, getSettings,
  getPushStatus, listSourceFolders, newRequestId, patchSettings, removeSourceFolder, sendTestPush,
} from "../../api/client";
import type { CalendarStatus, DeliverySettings, Health, PushStatus, SourceFolder, Voice } from "../../api/contracts";
import { PushSetupError, currentSubscription, pushSupport, turnOff, turnOn } from "../../pwa/push";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { DIRECTNESS, LANGUAGES } from "../me/Onboarding";
import { ModelSettings } from "./ModelSettings";
import { OwnerSettings } from "./OwnerSettings";
import { ReplyNameSettings } from "./ReplyNameSettings";
import { AppearanceLink } from "../../theme/AppearanceSettings";
import { PhoneSetup } from "./PhoneSetup";
const loadEditorsSettings = () => import("./EditorsSettings");
const loadSpendingSettings = () => import("./SpendingSettings");
const loadSpeechSettings = () => import("./SpeechSettings");
const loadCaptureSettings = () => import("./CaptureSettings");
const loadMailSettings = () => import("./MailSettings");
const loadConnectionsHealth = () => import("./ConnectionsHealth");
const loadBackupSettings = () => import("./BackupSettings");
const loadResearchSettings = () => import("./ResearchSettings");
const loadDebriefSettings = () => import("../debrief/DebriefSettings");
const loadAuditPanel = () => import("../audit/AuditPanel");

const INITIATIVE = [
  { id: "on_request" as const, label: "Only when I ask", description: "No proposals unless you request them." },
  { id: "within_goals" as const, label: "Within my goals", description: "May propose commissions and drafts for active goals. The default." },
];
const DETAIL = [
  { id: "brief" as const, label: "Brief", description: "Short answers; ask for more. The default." },
  { id: "balanced" as const, label: "Balanced", description: "A little more context and one example." },
  { id: "deep" as const, label: "Deep", description: "Thorough explanations." },
];
/** Optional tones on top of directness. They never change how evidence is checked. */
const VOICES: { id: Voice; label: string; description: string }[] = [
  { id: "plain", label: "Plain", description: "No particular character. The default." },
  { id: "senior_engineer", label: "Senior engineer", description: "Calm and practical, like pairing with a colleague." },
  { id: "coach", label: "Coach", description: "Encouraging and short, pointing at the next rep." },
  { id: "socratic", label: "Socratic", description: "Asks a good question before explaining." },
  { id: "dry_humour", label: "Dry humour", description: "A little wit now and then, never at your expense." },
];

const SETTING_SECTIONS = [
  ["settings-reply-name", "Your name"], ["settings-models", "Models"], ["settings-voice", "Voice"], ["settings-how-the-assistant-talks-to-you", "Preferences"],
  ["settings-editors", "Editors"], ["settings-daily-debrief", "Daily debrief"], ["settings-conversation-audit", "Conversation audit"], ["settings-spending", "Spending"], ["settings-web-research", "Web research"], ["settings-source-folders", "Source folders"],
  ["settings-connection-health", "Connection health"], ["settings-phone-setup", "Phone setup"], ["settings-phone-notifications", "Notifications"], ["settings-google-calendar", "Calendar"], ["settings-gmail", "Gmail"], ["settings-capture-from-the-browser", "Capture"], ["settings-memory-and-data", "Memory and data"], ["settings-backups", "Backups"],
] as const;

export function SettingsView({ providerMode, onDataChanged }: { providerMode: Health["provider_mode"]; onDataChanged?: () => void }) {
  const page = useRef<HTMLElement>(null);
  const setGroupsOpen = (open: boolean) => {
    page.current?.querySelectorAll<HTMLDetailsElement>("details[data-settings-group]").forEach(group => { group.open = open; });
  };
  return <section ref={page} className="page settings">
    <header className="page-header"><h1>Settings</h1><p>Make yourself at home.</p></header>
    <div className="settings-jump"><Field label="Jump to a setting"><select value="" onChange={event => {
      const id = event.target.value; const target = document.getElementById(id);
      if (!target || !page.current?.contains(target)) return;
      const group = target.closest<HTMLDetailsElement>("details[data-settings-group]"); if (group) group.open = true;
      window.location.hash = id; target.focus({ preventScroll: true }); target.scrollIntoView({ block: "start" });
    }}><option value="">Choose a section</option>{SETTING_SECTIONS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></Field></div>
    <nav className="settings-nav" aria-label="Settings sections">{SETTING_SECTIONS.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</nav>
    <div className="card-actions" aria-label="Settings group controls"><Button onClick={() => setGroupsOpen(false)}>Collapse all settings groups</Button><Button onClick={() => setGroupsOpen(true)}>Expand all settings groups</Button></div>
    <Section title="Look & feel" intro="Three ways to feel at home. Switch styles whenever you like."><AppearanceLink /></Section>
    <SettingsGroup title="Replies & voice" description="Your name, how replies sound and how much detail you like"><ReplyNameSettings />
    <Section title="Voice" intro="Speak a draft or listen to a reply. Spoken voice is separate from the assistant’s reply tone."><DeferredPanel name="voice settings" load={loadSpeechSettings}>{({ SpeechSettings }) => <SpeechSettings />}</DeferredPanel></Section>
    <DeliverySection />
    </SettingsGroup>
    <SettingsGroup title="Daily help" description="Reflection and learning feedback">
    <Section title="Daily debrief" intro="Each morning, look over yesterday's learning feedback and suggest a small focus for today."><DeferredPanel name="debrief settings" load={loadDebriefSettings}>{({ DebriefSettings }) => <DebriefSettings />}</DeferredPanel></Section>
    <Section title="Conversation audit"><DeferredPanel name="conversation audit" load={loadAuditPanel}>{({ AuditPanel }) => <AuditPanel />}</DeferredPanel></Section>
    </SettingsGroup>
    <SettingsGroup title="Advanced" description="Models, spending, research, editors and connections" initiallyOpen={false}>
    <ModelSettings providerMode={providerMode} />
    <Section title="Editors" intro="Manage editor access, file sharing and optional nudges."><DeferredPanel name="editor settings" load={loadEditorsSettings}>{({ EditorsSettings }) => <EditorsSettings />}</DeferredPanel></Section>
    <Section title="Spending" intro={<>Paid model calls need both limits. The assistant reserves a cost bound before each call and stops at the first limit reached.
      {providerMode === "demo" && " It's in demo mode now, so replies are free placeholders."}</>}><DeferredPanel name="spending settings" load={loadSpendingSettings}>{({ SpendingSettings }) => <SpendingSettings />}</DeferredPanel></Section>
    <Section title="Web research" intro="Tutor and coach replies may look things up on the web, at most two searches and three pages a reply."><DeferredPanel name="research settings" load={loadResearchSettings}>{({ ResearchSettings }) => <ResearchSettings />}</DeferredPanel></Section>
    <SourceFoldersSection />

    <Section title="Connection health" intro="Each outside service the assistant uses: whether it works, when it last did, and how to fix it."><DeferredPanel name="connection health" load={loadConnectionsHealth}>{({ ConnectionsHealth }) => <ConnectionsHealth />}</DeferredPanel></Section>
    <PhoneSetup />
    <PhoneNotificationsSection />
    <CalendarSection />
    <Section title="Gmail" intro="Bills, renewals, interviews and deadlines from one Gmail label become suggested to-dos. Only what was found is kept (with the line it came from), never the email itself."><DeferredPanel name="Gmail settings" load={loadMailSettings}>{({ MailSettings }) => <MailSettings />}</DeferredPanel></Section>
    <Section title="Capture from the browser" intro="A bookmarklet saves the page you're reading, or the text you selected, into a workspace as a source. Each browser gets its own capture key, which you can revoke here."><DeferredPanel name="capture settings" load={loadCaptureSettings}>{({ CaptureSettings }) => <CaptureSettings />}</DeferredPanel></Section>
    </SettingsGroup>
    <SettingsGroup title="Your data" description="Remembered facts, exports, deletion and nightly backups"><OwnerSettings onDataChanged={onDataChanged} />
      <Section title="Backups" intro="A full copy of the database and files, made every night."><DeferredPanel name="backup settings" load={loadBackupSettings}>{({ BackupSettings }) => <BackupSettings />}</DeferredPanel></Section></SettingsGroup>
  </section>;
}

function SettingsGroup({ title, description, children, initiallyOpen = false }: { title: string; description: string; children: ReactNode; initiallyOpen?: boolean }) {
  const group = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const reveal = () => {
      let id: string; try { id = decodeURIComponent(window.location.hash.slice(1)); } catch { return; }
      if (id && document.getElementById(id) && group.current?.contains(document.getElementById(id))) group.current.open = true;
    };
    const click = (event: MouseEvent) => { const anchor = (event.target as Element).closest?.('a[href^="#settings-"]'); if (anchor) { const target = document.getElementById(anchor.getAttribute('href')!.slice(1)); if (target && group.current?.contains(target)) group.current.open = true; } };
    reveal(); window.addEventListener('hashchange', reveal); window.addEventListener('popstate', reveal); document.addEventListener('click', click, true);
    return () => { window.removeEventListener('hashchange', reveal); window.removeEventListener('popstate', reveal); document.removeEventListener('click', click, true); };
  }, []);
  return <details ref={group} data-settings-group className="owner-settings-disclosure" open={initiallyOpen}><summary>{title}</summary><p className="section-intro">{description}</p>{children}</details>;
}

function Section({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  const id = `settings-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return <section className="settings-section" aria-labelledby={id}>
    <h2 id={id} tabIndex={-1}>{title}</h2>
    {intro && <p className="section-intro">{intro}</p>}
    {children}
  </section>;
}

function DeliverySection() {
  const [settings, setSettings] = useState<DeliverySettings | null>(null);
  const [status, setStatus] = useState("");
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [uncertain, setUncertain] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const locked = saving || loading || uncertain;
  const zones = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];

  const load = useCallback(async () => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setNotice(null); setLoading(true); setStatus("");
    try { const found = await getSettings(controller.signal); if (!controller.signal.aborted) { setSettings(found); setUncertain(false); } }
    catch (error) { if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load settings.", action: { label: "Reload saved preferences", run: () => void load() } }); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { reader.current?.abort(); writer.current?.abort(); }; }, [load]);

  const change = async (patch: Partial<DeliverySettings>, requestId = newRequestId()) => {
    if (!settings || writer.current || locked) return;
    const controller = new AbortController(); writer.current = controller;
    setSaving(true); setStatus("Saving…"); setNotice(null);
    try {
      const saved = await patchSettings(patch, requestId, controller.signal);
      if (controller.signal.aborted) return;
      setSettings(saved);
      setStatus("Saved.");
    } catch (error) {
      if (controller.signal.aborted) return;
      setStatus("");
      const ambiguous = !(error instanceof ApiError) || error.code === "offline" || error.status >= 500;
      setUncertain(ambiguous);
      setNotice({ message: ambiguous ? "Couldn't confirm that preference was saved. Showing the last confirmed choices. Reload saved preferences before another change." : error.message,
        action: ambiguous ? { label: "Reload saved preferences", run: () => void load() } : { label: "Retry preference", run: () => void change(patch, requestId) } });
    } finally { writer.current = null; if (!controller.signal.aborted) setSaving(false); }
  };

  return <Section title="How the assistant talks to you" intro="Delivery preferences, shared by Tutor, Coach, Mentor, and Thinking partner. The interviewer keeps a neutral voice.">
    <Notice notice={notice} />
    {loading && <Loading label="Loading reply preferences…" />}
    {settings && <>
      <ChoiceCards legend="Directness" name="directness" options={DIRECTNESS} value={settings.directness} disabled={locked} onChange={(directness) => void change({ directness })} />
      <ChoiceCards legend="Initiative" name="initiative" options={INITIATIVE} value={settings.initiative} disabled={locked} onChange={(initiative) => void change({ initiative })} />
      <ChoiceCards legend="Detail" name="detail" options={DETAIL} value={settings.detail} disabled={locked} onChange={(detail) => void change({ detail })} />
      <ChoiceCards legend="Language" name="language" options={LANGUAGES} value={settings.language} disabled={locked} onChange={(language) => void change({ language })} />
      <ChoiceCards legend="Reply tone" name="voice" options={VOICES} value={settings.voice ?? "plain"} disabled={locked} onChange={(voice) => void change({ voice })} />
      <Field label="Time zone" hint="Used for Today, daily limits, and reminders.">
        {zones.length
          ? <select value={settings.timezone} disabled={locked} onChange={(event) => void change({ timezone: event.target.value })}>
            {!zones.includes(settings.timezone) && <option value={settings.timezone}>{settings.timezone}</option>}
            {zones.map((zone) => <option key={zone} value={zone}>{zone}</option>)}
          </select>
          : <input key={settings.timezone} defaultValue={settings.timezone} disabled={locked} onBlur={(event) => event.target.value !== settings.timezone && void change({ timezone: event.target.value })} />}
      </Field>
      <p className="save-status" role="status">{status}</p>
    </>}
  </Section>;
}

function SourceFoldersSection() {
  const [folders, setFolders] = useState<SourceFolder[] | null>(null);
  const [path, setPath] = useState("");
  const [kind, setKind] = useState<SourceFolder["kind"]>("web_notes");
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    setNotice(null);
    try { setFolders(await listSourceFolders()); }
    catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load source folders.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (!path.trim() || busy) return;
    setBusy("add"); setNotice(null); setStatus("");
    try {
      const folder = await addSourceFolder(path.trim(), kind);
      setFolders((previous) => [...(previous ?? []), folder]);
      setPath("");
      setStatus("Folder added. The first scan may take a few minutes.");
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't add that folder." });
    } finally { setBusy(null); }
  };

  const remove = async (folder: SourceFolder) => {
    if (busy) return;
    setBusy(folder.id); setNotice(null); setStatus("");
    try {
      await removeSourceFolder(folder.id);
      setFolders((previous) => previous?.filter((f) => f.id !== folder.id) ?? null);
      setStatus(`Stopped reading ${folder.path}. Files in the folder are unchanged.`);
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
    {folders && <form className="settings-form" noValidate onSubmit={add}>
      <div className="field-row">
        <Field label="Folder path"><input placeholder="/Users/you/learning/notes/web" value={path} disabled={busy !== null} onChange={(e) => { setPath(e.target.value); setStatus(""); }} /></Field>
        <Field label="Kind"><select value={kind} disabled={busy !== null} onChange={(e) => { setKind(e.target.value as SourceFolder["kind"]); setStatus(""); }}>
          <option value="web_notes">Web Notes library</option>
          <option value="plain">Plain folder</option>
        </select></Field>
      </div>
      <div className="form-actions"><Button type="submit" variant="outline" busy={busy === "add"} disabled={!path.trim() || busy !== null}>Add folder</Button></div>
    </form>}
    <p className="save-status" role="status">{status}</p>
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
    setNotice(null);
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
      setNotice({ message: "Finish connecting in the new tab, then check the connection here.", action: { label: "Check connection", run: () => void load() } });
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
    {!calendar && !notice && <Loading label="Loading calendar connection…" />}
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
    {!status && !notice && <Loading label="Loading notification settings…" />}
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
