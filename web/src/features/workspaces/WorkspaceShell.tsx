import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ApiError, listWorkspaces, logout } from "../../api/client";
import type { AuthSession, Health, Workspace } from "../../api/contracts";
import { Link, navigate, parseRoute, useFragment, usePath, type Route } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { BrandMark, Icon, type IconName } from "../../ui/Icon";
import { EmptyState } from "../../ui/Notice";
import { DeferredPanel } from "../../ui/DeferredPanel";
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

  const nav = <PrimaryNav route={route} workspaces={workspaces} inboxCount={inbox.count} onNavigate={() => setMenuOpen(false)} />;

  return <ConversationLayout.Provider value={{ focused, setFocused: value => setFocusWorkspace(value ? focusTarget : null) }}><div className={`app${focused ? " is-chat-focused" : ""}${collapsed.value ? " is-nav-collapsed" : ""}`}>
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
    {appearanceOpen && <Dialog title="Appearance" className="appearance-dialog" onClose={closeAppearance}><AppearanceSettings embedded /></Dialog>}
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

function View({ route, data, onInboxChange }: { route: Route; data: ShellData; onInboxChange: () => void }) {
  switch (route.area) {
    case "notebooks": return <DeferredPanel name="notebook" load={loadNotebooks}>{module => <module.NotebookView data={data} pageId={route.pageId}/>}</DeferredPanel>;
    case "projects": return <DeferredPanel name="project practice" load={loadProjects}>{(module) => <module.ProjectsView data={data} sessionId={route.sessionId} />}</DeferredPanel>;
    case "today": return <TodayView data={data} />;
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

const NAV: { to: string; label: string; icon: IconName; area: Route["area"][] }[] = [
  { to: "/write", label: "Write", icon: "pen", area: ["write"] },
  { to: "/today", label: "Today", icon: "today", area: ["today"] },
  { to: "/chat", label: "Talk", icon: "thread", area: ["chat"] },
  { to: "/inbox", label: "Inbox", icon: "inbox", area: ["inbox"] },
  { to: "/library", label: "Library", icon: "library", area: ["library"] },
  { to: "/notebooks", label: "Notebook", icon: "pen", area: ["notebooks"] },
  { to: "/notes", label: "Notes", icon: "pen", area: ["notes"] },
  { to: "/learn", label: "Learning activities", icon: "learning", area: ["learn"] },
  { to: "/interview", label: "Interview", icon: "timer", area: ["interview"] },
  { to: "/dsa", label: "DSA practice", icon: "algorithm", area: ["dsa"] },
  { to: "/projects", label: "Project practice", icon: "project", area: ["projects"] },
  { to: "/me", label: "Me", icon: "me", area: ["me", "onboarding"] },
];

function PrimaryNav({ route, workspaces, inboxCount, onNavigate }: { route: Route; workspaces: Workspace[] | null; inboxCount: number; onNavigate: () => void }) {
  const groupId = useId();
  const groups = [
    { key: "day", title: "Your day", destinations: ["/today", "/write", "/chat", "/inbox", "/me"] },
    { key: "learning", title: "Learning", destinations: ["/notebooks", "/notes", "/library", "/learn"] },
    { key: "practice", title: "Practice", destinations: ["/interview", "/dsa", "/projects"] },
  ];
  const visibleWorkspaces = (workspaces ?? []).slice(0, 20);
  if (route.area === "workspace") {
    const active = workspaces?.find((w) => w.id === route.workspaceId);
    if (active && !visibleWorkspaces.some((w) => w.id === active.id)) visibleWorkspaces.push(active);
  }
  const initials = visibleWorkspaces.map(workspace => {
    const words = workspace.title.trim().split(/\s+/u);
    return (words.length > 1 ? words.slice(0, 2).map(word => Array.from(word)[0]).join("") : Array.from(words[0] ?? "").slice(0, 2).join("")).toLocaleUpperCase() || "W";
  });
  const usedMonograms = new Set<string>();
  const monograms = initials.map((value, index) => {
    let candidate = value;
    let suffix = index + 1;
    while (usedMonograms.has(candidate)) candidate = `${Array.from(value)[0]}${(suffix++).toString(36).toUpperCase()}`;
    usedMonograms.add(candidate);
    return candidate;
  });
  const current = (active: boolean) => active ? "page" as const : undefined;
  return <nav aria-label="Primary" className="primary-nav">
    {groups.map(group => <div className={`nav-group nav-group-${group.key}`} role="group" aria-labelledby={`${groupId}-${group.key}`} key={group.key}>
      <h2 className="nav-group-title" id={`${groupId}-${group.key}`}>{group.title}</h2>
      <ul>{group.destinations.map(destination => NAV.find(item => item.to === destination)!).map((item) => <li key={item.to}>
        <Link to={item.to} title={item.label} className="rail-link" aria-current={current(item.area.includes(route.area))} onClick={onNavigate}>
          <Icon name={item.icon} /><span className="nav-label">{item.label}</span>
          {item.to === "/inbox" && inboxCount > 0 && <span className="count" aria-label={`${inboxCount} waiting`}>{inboxCount}</span>}
        </Link>
      </li>)}</ul>
    </div>)}
    <h2 className="rail-section-label"><Link to="/workspaces" aria-current={current(route.area === "workspaces")} onClick={onNavigate}>Workspaces</Link></h2>
    <ul className="workspace-links">
      {visibleWorkspaces.map((workspace, index) => <li key={workspace.id}>
        <Link to={`/workspaces/${encodeURIComponent(workspace.id)}`} title={workspace.title} className="rail-link rail-link-small"
          aria-current={current(route.area === "workspace" && route.workspaceId === workspace.id)} onClick={onNavigate}>
          <span className="workspace-folder" aria-hidden="true"><Icon name="workspace" size={18} /></span><span className="workspace-monogram" aria-hidden="true">{monograms[index]}</span><span className="nav-label">{workspace.title}</span>
        </Link>
      </li>)}
      {(workspaces?.length ?? 0) > 20 && <li><Link to="/workspaces" title="All workspaces" className="rail-link rail-link-small" onClick={onNavigate}><Icon name="workspace" size={18} /><span className="nav-label">Find in all {workspaces?.length} loaded workspaces</span></Link></li>}
      <li><Link to="/workspaces" title="New workspace" className="rail-link rail-link-small rail-link-add" onClick={onNavigate}><Icon name="plus" size={18} /><span className="nav-label">New workspace</span></Link></li>
    </ul>
    <ul className="nav-end">
      <li><Link to="/settings" title="Settings" className="rail-link" aria-current={current(route.area === "settings")} onClick={onNavigate}><Icon name="settings" /><span className="nav-label">Settings</span></Link></li>
    </ul>
  </nav>;
}

function areaTitle(route: Route, workspaces: Workspace[] | null): string {
  if (route.area === "workspace") return workspaces?.find((w) => w.id === route.workspaceId)?.title ?? "Workspace";
  return { write: "Write", notebooks: "Notebook", letter: "Letter", correspondents: "Who writes to you", chat: "Talk", notes: "Notes", learn: "Learning activities", projects: "Project practice", today: "Today", workspaces: "Workspaces", library: "Library", me: "Me", onboarding: "About me", inbox: "Inbox", interview: "Interview", dsa: "DSA practice", settings: "Settings", missing: "Assistant" }[route.area];
}
