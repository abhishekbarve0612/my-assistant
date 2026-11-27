import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ApiError, listWorkspaces, logout } from "../../api/client";
import type { AuthSession, Health, Workspace } from "../../api/contracts";
import { Link, navigate, parseRoute, useFragment, usePath, type Route } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { BrandMark, Icon, type IconName } from "../../ui/Icon";
import { EmptyState } from "../../ui/Notice";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { useAppearance } from "../../theme/appearance";
import { AppearanceLink, AppearanceSettings, OPEN_APPEARANCE } from "../../theme/AppearanceSettings";
import { InboxView, useInboxCount } from "../inbox/InboxView";
import { useReminderNotifications } from "../today/useReminderNotifications";
import { SettingsView } from "../settings/SettingsView";
import { TodayView } from "../today/TodayView";
import { WorkspaceView, WorkspacesIndex } from "./WorkspaceView";
import { ConversationLayout } from "./ConversationLayout";
import { useStoredDraft } from "../../drafts";
import { WriteView } from "../letters/WriteView";
import { LetterView } from "../letters/LetterView";
import { CorrespondentsView } from "../letters/CorrespondentsView";
import { useAppViewport } from "./useAppViewport";

export interface ShellData {
  workspaces: Workspace[] | null;
  workspacesError: string | null;
  reloadWorkspaces: () => Promise<void>;
  addWorkspace: (workspace: Workspace) => void;
  providerMode: Health["provider_mode"];
}

/** The app frame: primary navigation (rail, or a menu sheet on narrow screens) and the routed view. */
export function WorkspaceShell({ session, health, onSignedOut }: { session: AuthSession; health: Health; onSignedOut: () => void }) {
  useAppViewport();
  const { style } = useAppearance();
  const path = usePath();
  const fragment = useFragment();
  const route = parseRoute(path);
  const main = useRef<HTMLElement>(null);
  const previousPath = useRef(path);
  const previousFragment = useRef(fragment);
  useReminderNotifications();
  const [workspaces, setWorkspaces] = useState<Workspace[] | null>(null);
  const [workspacesError, setWorkspacesError] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const [focusWorkspace, setFocusWorkspace] = useState<string | null>(null);
  const collapsed = useStoredDraft("navigation-collapsed", false, (value): value is boolean => typeof value === "boolean");
  const focusTarget = route.area === "notebooks" ? `notebook:${route.pageId}` : route.area === "write" ? "scratchpad" : route.area === "workspace" && route.view === "conversation" ? route.workspaceId : null;
  const focused = focusTarget !== null && focusWorkspace === focusTarget;
  useEffect(() => { if (focusWorkspace !== focusTarget) setFocusWorkspace(null); }, [focusTarget, focusWorkspace]);
  useEffect(() => { reportReadingFocus(focused); }, [focused]);
  useEffect(() => {
    // The Mac app's global Write shortcut (and other native entry points) open a page here.
    const open = (event: Event) => {
      const path = (event as CustomEvent<unknown>).detail;
      if (typeof path === "string" && path.startsWith("/") && !path.startsWith("//")) navigate(path);
    };
    window.addEventListener("assistant:open-path", open);
    return () => window.removeEventListener("assistant:open-path", open);
  }, []);
  useEffect(() => {
    const exit = () => setFocusWorkspace(null);
    window.addEventListener("assistant:exit-reading-focus", exit);
    return () => {
      window.removeEventListener("assistant:exit-reading-focus", exit);
      reportReadingFocus(false);
    };
  }, []);
  useEffect(() => {
    const open = () => { setMenuOpen(false); setAppearanceOpen(true); };
    window.addEventListener(OPEN_APPEARANCE, open);
    return () => window.removeEventListener(OPEN_APPEARANCE, open);
  }, []);
  useEffect(() => { if (path === "/settings" && fragment === "#settings-appearance") setAppearanceOpen(true); }, [path, fragment]);
  const closeAppearance = () => {
    setAppearanceOpen(false);
    if (path === "/settings" && fragment === "#settings-appearance") navigate("/settings", { replace: true });
  };
  const inbox = useInboxCount();
  const title = areaTitle(route, workspaces);
  useEffect(() => { document.title = `${title} · Assistant`; }, [title]);
  useEffect(() => {
    let target: HTMLElement | null = null;
    try { if (fragment) target = document.getElementById(decodeURIComponent(fragment.slice(1))); }
    catch { /* Ignore malformed fragments, like malformed route identities. */ }
    if (target && main.current?.contains(target)) {
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
    } else if (previousPath.current !== path || previousFragment.current && !fragment) {
      main.current?.focus({ preventScroll: true });
      if (previousPath.current === path && main.current) main.current.scrollTop = 0;
    }
    previousPath.current = path;
    previousFragment.current = fragment;
  }, [path, fragment]);

  const reloadWorkspaces = useCallback(async () => {
    try {
      setWorkspaces(await listWorkspaces());
      setWorkspacesError(null);
    } catch (error) {
      setWorkspacesError(error instanceof ApiError ? error.message : "Couldn't load workspaces.");
    }
  }, []);
  useEffect(() => { void reloadWorkspaces(); }, [reloadWorkspaces]);

  const data: ShellData = {
    workspaces, workspacesError, reloadWorkspaces, providerMode: health.provider_mode,
    addWorkspace: (workspace) => setWorkspaces((previous) => previous?.some((w) => w.id === workspace.id) ? previous : [...(previous ?? []), workspace]),
  };

  const signOut = async () => {
    try { await logout(); } finally { onSignedOut(); }
  };

  const nav = <PrimaryNav route={route} inboxCount={inbox.count} letterCount={inbox.letterCount} onNavigate={() => setMenuOpen(false)} />;

  return <ConversationLayout.Provider value={{ focused, setFocused: value => setFocusWorkspace(value ? focusTarget : null) }}><div className={`app${focused ? " is-chat-focused" : ""}${style === "rooms" && collapsed.value ? " is-nav-collapsed" : ""}`} data-room={roomOf(route.area) ?? undefined}>
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="topbar" hidden={focused}>
      <Button type="button" className="icon-button" aria-label="Open navigation" onClick={() => setMenuOpen(true)}><Icon name="menu" /></Button>
      <span className="topbar-title">{areaTitle(route, workspaces)}</span>
      {health.provider_mode === "demo" && <span className="mode-chip">Demo</span>}
      <AppearanceLink compact />
    </header>
    <aside className="rail" hidden={focused}>
      <Button className="icon-button nav-collapse" aria-label={collapsed.value ? "Expand navigation" : "Collapse navigation"} title={collapsed.value ? "Expand navigation" : "Collapse navigation"} onClick={() => collapsed.setValue(value => !value)}><Icon name="menu" /></Button>
      <div className="brand"><BrandMark /><span className="brand-name">Assistant</span></div>
      {nav}
      <div className="rail-bottom">
        <AppearanceLink />
        {health.provider_mode === "demo" && <p className="mode-note"><span className="mode-chip">Demo</span> Replies are free placeholders until a live model is set up.</p>}
        {session.mode === "login" && <Button type="button" className="rail-link" onClick={() => void signOut()}><Icon name="logout" />Sign out</Button>}
      </div>
    </aside>
    {menuOpen && <Dialog title="Navigate" sheet onClose={() => setMenuOpen(false)} className="nav-sheet">{nav}
      {session.mode === "login" && <Button type="button" className="rail-link" onClick={() => void signOut()}><Icon name="logout" />Sign out</Button>}
    </Dialog>}
    <main ref={main} id="main" className="main" tabIndex={-1}>
      <View route={route} data={data} onInboxChange={inbox.refresh} />
    </main>
    {appearanceOpen && <Dialog dismissOnBackdrop title="Appearance" className="appearance-dialog" onClose={closeAppearance}><AppearanceSettings embedded /></Dialog>}
  </div></ConversationLayout.Provider>;
}

/** The Mac wrapper mirrors this existing reading state; task Focus Guard is independent. */
function reportReadingFocus(focused: boolean) {
  const native = window as Window & { webkit?: { messageHandlers?: { readingFocus?: { postMessage: (body: { focused: boolean }) => void } } } };
  native.webkit?.messageHandlers?.readingFocus?.postMessage({ focused });
}

const loadLearn = () => import("../learn/LearnView");
const loadInterview = () => import("../interview/InterviewView");
const loadLibrary = () => import("../library/LibraryView");
const loadNotebooks = () => import("../notebooks/NotebookView");
const loadNotes = () => import("../notes/NotesView");
const loadMe = () => import("../me/MeView");
const loadChat = () => import("../me/ChatView");
const loadDsa = () => import("../dsa/DsaView");
const loadProjects = () => import("../projects/ProjectsView");
const loadStudyCoach = () => import("../study-coach/StudyCoachView");

function View({ route, data, onInboxChange }: { route: Route; data: ShellData; onInboxChange: () => void }) {
  switch (route.area) {
    case "notebooks": return <DeferredPanel name="notebook" load={loadNotebooks}>{module => <module.NotebookView data={data} pageId={route.pageId}/>}</DeferredPanel>;
    case "projects": return <DeferredPanel name="project practice" load={loadProjects}>{(module) => <module.ProjectsView data={data} sessionId={route.sessionId} />}</DeferredPanel>;
    case "today": return <TodayView data={data} />;
    case "study_coach": return <DeferredPanel name="Study Coach" load={loadStudyCoach}>{module => <module.StudyCoachView />}</DeferredPanel>;
    case "chat": return <DeferredPanel name="Talk" load={loadChat}>{(module) => <module.ChatView data={data} />}</DeferredPanel>;
    case "learn": return <DeferredPanel name="learning activities" load={loadLearn}>{(module) => <module.LearnView data={data} />}</DeferredPanel>;
    case "workspaces": return <WorkspacesIndex data={data} />;
    case "workspace": return <WorkspaceView key={route.workspaceId} route={route} data={data} />;
    case "library": return <DeferredPanel name="library" load={loadLibrary}>{(module) => <module.LibraryView route={route} data={data} />}</DeferredPanel>;
    case "notes": return <DeferredPanel name="notes" load={loadNotes}>{(module) => <module.NotesView data={data} />}</DeferredPanel>;
    case "me": return <DeferredPanel name="Me" load={loadMe}>{(module) => <module.MeView data={data} />}</DeferredPanel>;
    case "onboarding": return <DeferredPanel name="About me" load={loadMe}>{(module) => <module.AboutMeRoute />}</DeferredPanel>;
    case "write": return <WriteView />;
    case "letter": return <LetterView key={route.letterId} id={route.letterId} />;
    case "correspondents": return <CorrespondentsView key={route.correspondentId ?? "all"} id={route.correspondentId} />;
    case "inbox": return <InboxView onChange={onInboxChange} />;
    case "interview": return <DeferredPanel name="interview" load={loadInterview}>{(module) => <module.InterviewView route={route} data={data} />}</DeferredPanel>;
    case "dsa": return <DeferredPanel name="DSA practice" load={loadDsa}>{(module) => <module.DsaView data={data} threadId={route.threadId} />}</DeferredPanel>;
    case "settings": return <SettingsView providerMode={data.providerMode} onDataChanged={() => void data.reloadWorkspaces()} />;
    case "missing": return <section className="page"><EmptyState title="Nothing here" action={<Link className="button button-outline" to="/today">Go to Today</Link>}>This address doesn't match a page.</EmptyState></section>;
  }
}

type Room = "today" | "study" | "write" | "notes" | "practice";
/** The rooms: the few places with a clear purpose. Every other page sits under More. */
const ROOMS: { to: string; label: string; icon: IconName; room: Room; area: Route["area"][] }[] = [
  { to: "/today", label: "Today", icon: "today", room: "today", area: ["today"] },
  { to: "/workspaces", label: "Study", icon: "learning", room: "study", area: ["workspaces", "workspace"] },
  { to: "/write", label: "Write", icon: "pen", room: "write", area: ["write", "letter", "correspondents"] },
  { to: "/notebooks", label: "Notebook", icon: "notebook", room: "notes", area: ["notebooks"] },
  { to: "/learn", label: "Practice", icon: "target", room: "practice", area: ["learn"] },
];
const MORE: { to: string; label: string; icon: IconName; area: Route["area"][] }[] = [
  { to: "/study-coach", label: "Study Coach", icon: "target", area: ["study_coach"] },
  { to: "/chat", label: "Talk", icon: "thread", area: ["chat"] },
  { to: "/inbox", label: "Inbox", icon: "inbox", area: ["inbox"] },
  { to: "/notes", label: "Notes", icon: "pen", area: ["notes"] },
  { to: "/library", label: "Library", icon: "library", area: ["library"] },
  { to: "/interview", label: "Interview", icon: "timer", area: ["interview"] },
  { to: "/dsa", label: "DSA practice", icon: "algorithm", area: ["dsa"] },
  { to: "/projects", label: "Project practice", icon: "project", area: ["projects"] },
  { to: "/me", label: "Me", icon: "me", area: ["me", "onboarding"] },
];

/** Which room a page belongs to, so its color and the active room follow you into sub-pages. */
export function roomOf(area: Route["area"]): Room | null {
  const room = ROOMS.find(item => item.area.includes(area))?.room;
  if (room) return room;
  if (area === "study_coach") return "study";
  if (area === "notes" || area === "library") return "notes";
  if (area === "interview" || area === "dsa" || area === "projects") return "practice";
  if (area === "chat") return "today";
  return null;
}

function PrimaryNav({ route, inboxCount, letterCount, onNavigate }: { route: Route; inboxCount: number; letterCount: number; onNavigate: () => void }) {
  const { style } = useAppearance();
  const [phone, setPhone] = useState(() => window.matchMedia?.("(max-width: 760px)").matches ?? false);
  useEffect(() => {
    const media = window.matchMedia?.("(max-width: 760px)");
    if (!media) return;
    const changed = () => setPhone(media.matches);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  // Rooms is an inline navigation section. Desk, Companion and phone sheets use transient choices.
  const inline = style === "rooms" && !phone;
  const activeSecondary = MORE.some(item => item.area.includes(route.area));
  const [sidebarOpen, setSidebarOpen] = useState(activeSecondary);
  const [popupOpen, setPopupOpen] = useState(false);
  const moreOpen = inline ? sidebarOpen : popupOpen;
  const setMoreOpen = inline ? setSidebarOpen : setPopupOpen;
  const moreRef = useRef<HTMLDivElement>(null);
  const moreId = useId();
  const path = usePath();
  useEffect(() => {
    setPopupOpen(false);
    if (inline && activeSecondary) setSidebarOpen(true);
  }, [path, inline, activeSecondary]);
  useEffect(() => {
    if (inline || !popupOpen) return;
    const outside = (event: PointerEvent) => { if (event.target instanceof Node && !moreRef.current?.contains(event.target)) setPopupOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setPopupOpen(false); moreRef.current?.querySelector<HTMLButtonElement>("button")?.focus(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [inline, popupOpen]);
  const badge = (count: number) => count > 99 ? "99+" : String(count);
  const current = (active: boolean) => active ? "page" as const : undefined;
  return <nav aria-label="Primary" className="primary-nav">
    <ul className="room-links">{ROOMS.map(item => <li key={item.to}>
      <Link to={item.to} aria-label={item.label} aria-description={item.room === "write" && letterCount ? `${letterCount} new ${letterCount === 1 ? "letter" : "letters"}` : undefined} title={item.room === "write" && letterCount ? `Write · ${letterCount} new letters` : item.label} className={`room-link room-${item.room}`} data-room={item.room}
        aria-current={current(item.area.includes(route.area))} data-in-room={roomOf(route.area) === item.room ? "" : undefined} onClick={onNavigate}>
        <span className="room-icon"><Icon name={item.icon} /></span><span className="nav-label">{item.label}</span>{item.room === "write" && letterCount > 0 && <span className="count room-letter-count" aria-hidden="true">{badge(letterCount)}</span>}
      </Link>
    </li>)}</ul>
    <div ref={moreRef} className="nav-more" data-open={moreOpen ? "" : undefined}>
      <Button type="button" className="rail-link nav-more-toggle" aria-label="More" aria-description={inboxCount > 0 ? `${inboxCount} waiting in Inbox` : undefined} aria-expanded={moreOpen} aria-controls={moreId} onClick={() => setMoreOpen(open => !open)}>
        <Icon name="more" /><span className="nav-label">More</span>
        {inboxCount > 0 && <span className="count" aria-label={`${inboxCount} waiting in Inbox`}>{badge(inboxCount)}</span>}
      </Button>
      {/* Always in the page so links and shortcuts keep working; the style sheet folds it away until opened. */}
      <ul className="more-links" id={moreId} hidden={!moreOpen}>{MORE.map(item => <li key={item.to}>
        <Link to={item.to} title={item.label} className="rail-link rail-link-small" aria-current={current(item.area.includes(route.area))} onClick={() => { if (!inline) setPopupOpen(false); onNavigate(); }}>
          <Icon name={item.icon} size={18} /><span className="nav-label">{item.label}</span>
          {item.to === "/inbox" && inboxCount > 0 && <span className="count" aria-label={`${inboxCount} waiting`}>{badge(inboxCount)}</span>}
        </Link>
      </li>)}</ul>
    </div>
    <ul className="nav-end">
      <li><Link to="/settings" title="Settings" aria-label="Settings" className="rail-link" aria-current={current(route.area === "settings")} onClick={onNavigate}><Icon name="settings" /><span className="nav-label">Settings</span></Link></li>
    </ul>
  </nav>;
}

function areaTitle(route: Route, workspaces: Workspace[] | null): string {
  if (route.area === "workspace") return workspaces?.find((w) => w.id === route.workspaceId)?.title ?? "Subject";
  return { write: "Write", notebooks: "Notebook", letter: "Letter", correspondents: "Who writes to you", chat: "Talk", notes: "Notes", learn: "Practice", projects: "Project practice", today: "Today", study_coach: "Study Coach", workspaces: "Study", library: "Library", me: "Me", onboarding: "About me", inbox: "Inbox", interview: "Interview", dsa: "DSA practice", settings: "Settings", missing: "Assistant" }[route.area];
}
