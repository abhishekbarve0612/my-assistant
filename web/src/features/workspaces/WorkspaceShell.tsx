import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, listWorkspaces, logout } from "../../api/client";
import type { AuthSession, Health, Workspace } from "../../api/contracts";
import { Link, parseRoute, useFragment, usePath, type Route } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { BrandMark, Icon, type IconName } from "../../ui/Icon";
import { EmptyState } from "../../ui/Notice";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { AppearanceLink } from "../../theme/AppearanceSettings";
import { InboxView, useInboxCount } from "../inbox/InboxView";
import { InterviewView } from "../interview/InterviewView";
import { LibraryView } from "../library/LibraryView";
import { AboutMeRoute, MeView } from "../me/MeView";
import { useReminderNotifications } from "../today/useReminderNotifications";
import { SettingsView } from "../settings/SettingsView";
import { TodayView } from "../today/TodayView";
import { WorkspaceView, WorkspacesIndex } from "./WorkspaceView";

export interface ShellData {
  workspaces: Workspace[] | null;
  workspacesError: string | null;
  reloadWorkspaces: () => Promise<void>;
  addWorkspace: (workspace: Workspace) => void;
  providerMode: Health["provider_mode"];
}

/** The app frame: primary navigation (rail, or a menu sheet on narrow screens) and the routed view. */
export function WorkspaceShell({ session, health, onSignedOut }: { session: AuthSession; health: Health; onSignedOut: () => void }) {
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

  return <div className="app">
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="topbar">
      <Button type="button" className="icon-button" aria-label="Open navigation" onClick={() => setMenuOpen(true)}><Icon name="menu" /></Button>
      <span className="topbar-title">{areaTitle(route, workspaces)}</span>
      {health.provider_mode === "demo" && <span className="mode-chip">Demo</span>}
      <AppearanceLink compact />
    </header>
    <aside className="rail">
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
  </div>;
}

const loadDsa = () => import("../dsa/DsaView");

function View({ route, data, onInboxChange }: { route: Route; data: ShellData; onInboxChange: () => void }) {
  switch (route.area) {
    case "today": return <TodayView data={data} />;
    case "workspaces": return <WorkspacesIndex data={data} />;
    case "workspace": return <WorkspaceView key={route.workspaceId} route={route} data={data} />;
    case "library": return <LibraryView route={route} data={data} />;
    case "me": return <MeView data={data} />;
    case "onboarding": return <AboutMeRoute />;
    case "inbox": return <InboxView onChange={onInboxChange} />;
    case "interview": return <InterviewView route={route} data={data} />;
    case "dsa": return <DeferredPanel name="DSA practice" load={loadDsa}>{(module) => <module.DsaView data={data} threadId={route.threadId} />}</DeferredPanel>;
    case "settings": return <SettingsView providerMode={data.providerMode} onDataChanged={() => void data.reloadWorkspaces()} />;
    case "missing": return <section className="page"><EmptyState title="Nothing here" action={<Link className="button button-outline" to="/today">Go to Today</Link>}>This address doesn't match a page.</EmptyState></section>;
  }
}

const NAV: { to: string; label: string; icon: IconName; area: Route["area"][] }[] = [
  { to: "/today", label: "Today", icon: "today", area: ["today"] },
  { to: "/inbox", label: "Inbox", icon: "inbox", area: ["inbox"] },
  { to: "/library", label: "Library", icon: "library", area: ["library"] },
  { to: "/interview", label: "Interview", icon: "timer", area: ["interview"] },
  { to: "/dsa", label: "DSA practice", icon: "workspace", area: ["dsa"] },
  { to: "/me", label: "Me", icon: "me", area: ["me", "onboarding"] },
];

function PrimaryNav({ route, workspaces, inboxCount, onNavigate }: { route: Route; workspaces: Workspace[] | null; inboxCount: number; onNavigate: () => void }) {
  const current = (active: boolean) => active ? "page" as const : undefined;
  return <nav aria-label="Primary" className="primary-nav">
    <ul>
      {NAV.map((item) => <li key={item.to}>
        <Link to={item.to} className="rail-link" aria-current={current(item.area.includes(route.area))} onClick={onNavigate}>
          <Icon name={item.icon} />{item.label}
          {item.to === "/inbox" && inboxCount > 0 && <span className="count" aria-label={`${inboxCount} waiting`}>{inboxCount}</span>}
        </Link>
      </li>)}
    </ul>
    <h2 className="rail-section-label"><Link to="/workspaces" aria-current={current(route.area === "workspaces")} onClick={onNavigate}>Workspaces</Link></h2>
    <ul className="workspace-links">
      {workspaces?.map((workspace) => <li key={workspace.id}>
        <Link to={`/workspaces/${encodeURIComponent(workspace.id)}`} className="rail-link rail-link-small"
          aria-current={current(route.area === "workspace" && route.workspaceId === workspace.id)} onClick={onNavigate}>
          <Icon name="workspace" size={18} />{workspace.title}
        </Link>
      </li>)}
      <li><Link to="/workspaces" className="rail-link rail-link-small rail-link-add" onClick={onNavigate}><Icon name="plus" size={18} />New workspace</Link></li>
    </ul>
    <ul className="nav-end">
      <li><Link to="/settings" className="rail-link" aria-current={current(route.area === "settings")} onClick={onNavigate}><Icon name="settings" />Settings</Link></li>
    </ul>
  </nav>;
}

function areaTitle(route: Route, workspaces: Workspace[] | null): string {
  if (route.area === "workspace") return workspaces?.find((w) => w.id === route.workspaceId)?.title ?? "Workspace";
  return { today: "Today", workspaces: "Workspaces", library: "Library", me: "Me", onboarding: "About me", inbox: "Inbox", interview: "Interview", dsa: "DSA practice", settings: "Settings", missing: "Assistant" }[route.area];
}
