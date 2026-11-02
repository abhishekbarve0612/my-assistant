import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, createWorkspace, listThreads, newRequestId } from "../../api/client";
import type { Thread } from "../../api/contracts";
import { Link, navigate, paths, type Route } from "../../router";
import { DeferredPanel } from "../../ui/DeferredPanel";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading, Notice, type NoticeState } from "../../ui/Notice";
import { ROLE_LABELS } from "../conversation/ConversationView";
import { DsaConversation } from "../dsa/DsaConversation";
import { LibraryStudio } from "../library/LibraryStudio";
import { PracticeView } from "../practice/PracticeView";
import { ReturnBrief } from "./ReturnBrief";
import type { ShellData } from "./WorkspaceShell";
import { useConversationLayout } from "./ConversationLayout";
import { NewThreadDialog } from "./NewThreadDialog";
import { Dialog } from "../../ui/Dialog";
const loadDecisions = () => import("../decisions/DecisionsView");
const loadWorkshops = () => import("../workshops/WorkshopsView");

/** Lists workspaces and creates new ones. A workspace groups one subject or goal. */
export function WorkspacesIndex({ data }: { data: ShellData }) {
  const [filter, setFilter] = useState("");
  const [visibleCount, setVisibleCount] = useState(20);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [requestId, setRequestId] = useState(newRequestId);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || busy) return;
    setBusy(true); setNotice(null);
    try {
      const workspace = await createWorkspace(title.trim(), requestId);
      data.addWorkspace(workspace);
      setTitle(""); setRequestId(newRequestId());
      navigate(paths.workspace(workspace.id));
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't create the workspace. Try again." });
    } finally { setBusy(false); }
  };

  const matching = (data.workspaces ?? []).filter(w => w.title.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase()));
  return <section className="page">
    <header className="page-header"><h1>Workspaces</h1><p>Each workspace holds one subject or goal, with its threads, material, and practice.</p></header>
    <form className="inline-form" onSubmit={submit}>
      <label htmlFor="new-workspace" className="sr-only">Workspace name</label>
      <input id="new-workspace" placeholder="New workspace, like “Distributed systems”" maxLength={200} value={title}
        onChange={(event) => { setTitle(event.target.value); setRequestId(newRequestId()); }} />
      <Button type="submit" variant="primary" busy={busy} disabled={!title.trim()}>Create workspace</Button>
    </form>
    <Notice notice={notice} />
    {data.workspacesError && <Notice notice={{ message: data.workspacesError, action: { label: "Retry", run: () => void data.reloadWorkspaces() } }} />}
    {data.workspaces === null && !data.workspacesError && <Loading />}
    {data.workspaces?.length === 0 && <EmptyState title="No workspaces yet">Name one above for whatever you're learning now. You can add more any time.</EmptyState>}
    {(data.workspaces?.length ?? 0) > 20 && <div>
      <Field label="Find loaded workspaces"><input value={filter} onChange={event => { setFilter(event.target.value); setVisibleCount(20); }} /></Field>
      <p className="muted" role="status">Showing {Math.min(visibleCount, matching.length)} of {matching.length} matching workspaces · {data.workspaces?.length} loaded.</p>
      {matching.length === 0 && <p>No loaded workspaces match this name.</p>}
    </div>}
    {!!data.workspaces?.length && <ul className="card-list">
      {matching.slice(0, visibleCount).map((workspace) => <li key={workspace.id}>
        <Link className="card card-link" to={paths.workspace(workspace.id)}><Icon name="workspace" /><span>{workspace.title}</span></Link>
      </li>)}
    </ul>}
    {matching.length > visibleCount && <Button onClick={() => setVisibleCount(count => count + 20)}>Show more loaded workspaces</Button>}
  </section>;
}

type WorkspaceRoute = Extract<Route, { area: "workspace" }>;

/** One workspace: its threads and the Conversation, Material, and Practice subviews. */
export function WorkspaceView({ route, data }: { route: WorkspaceRoute; data: ShellData }) {
  const { focused, setFocused } = useConversationLayout();
  const [narrow, setNarrow] = useState(() => window.matchMedia?.("(max-width: 1100px)").matches ?? false);
  const [threadsVisible, setThreadsVisible] = useState(() => !(window.matchMedia?.("(max-width: 1100px)").matches ?? false));
  useEffect(() => {
    const media = window.matchMedia?.("(max-width: 1100px)");
    if (!media) return;
    const resize = () => { setNarrow(media.matches); setThreadsVisible(!media.matches); };
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, []);
  const [creating, setCreating] = useState(false);
  const workspace = data.workspaces?.find((w) => w.id === route.workspaceId);
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [selectedThreadId, setSelectedThreadId] = useState(route.threadId);
  const [conversationSeen, setConversationSeen] = useState(route.view === "conversation");
  useEffect(() => {
    if (route.view === "conversation") {
      setConversationSeen(true);
      if (route.threadId) setSelectedThreadId(route.threadId);
    }
  }, [route.view, route.threadId]);
  const [error, setError] = useState<ApiError | null>(null);
  const [noteId, setNoteId] = useState<string | null>(null);
  const [side, setSide] = useState(false);
  const [materialSeen, setMaterialSeen] = useState(route.view === "material");
  useEffect(() => { if (route.view === "material") setMaterialSeen(true); }, [route.view]);

  const load = useCallback(async () => {
    setError(null);
    try { setThreads(await listThreads(route.workspaceId)); }
    catch (failure) { setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't load threads." })); }
  }, [route.workspaceId]);
  useEffect(() => { void load(); }, [load]);

  // Opening a workspace lands on its most recent thread.
  useEffect(() => {
    if (route.view === "conversation" && !route.threadId && threads?.length) {
      navigate(paths.thread(route.workspaceId, threads[threads.length - 1].id), { replace: true });
    }
  }, [route.view, route.threadId, route.workspaceId, threads]);

  if (error?.code === "not_found") {
    return <section className="page"><EmptyState title="Workspace not found" action={<Link className="button button-outline" to="/workspaces">All workspaces</Link>}>It may have been archived, or the link is wrong.</EmptyState></section>;
  }
  const activeId = route.view === "conversation" ? route.threadId : selectedThreadId;
  const thread = threads?.find((t) => t.id === activeId)
    ?? (route.view !== "conversation" && !activeId ? threads?.at(-1) : null) ?? null;
  const tabs = [
    { id: "conversation", label: "Conversation", to: thread ? paths.thread(route.workspaceId, thread.id) : paths.workspace(route.workspaceId) },
    { id: "material", label: "Material", to: paths.view(route.workspaceId, "material") },
    { id: "practice", label: "Practice", to: paths.view(route.workspaceId, "practice") },
    { id: "workshops", label: "Workshops", to: paths.view(route.workspaceId, "workshops") },
    { id: "decisions", label: "Decisions", to: paths.view(route.workspaceId, "decisions") },
  ];

  const threadToggle = !focused && <Button className="icon-button thread-toggle" title={threadsVisible ? "Hide threads" : "Show threads"} aria-label={threadsVisible ? "Hide threads" : "Show threads"} aria-expanded={threadsVisible} aria-haspopup={narrow ? "dialog" : undefined} aria-controls={`threads-${route.workspaceId}${narrow ? "-drawer" : ""}`} onClick={() => setThreadsVisible(!threadsVisible)}><Icon name="chevron" size={16} style={{ transform: threadsVisible ? "rotate(90deg)" : "rotate(-90deg)" }} /></Button>;
  const conversationActions = <div className="conversation-layout-actions">
    <Button onClick={() => setCreating(true)}><Icon name="plus" size={18} /><span>New thread</span></Button>
    <Button aria-pressed={focused} onClick={() => setFocused(!focused)}>{focused ? "Exit Focus" : "Focus"}</Button>
  </div>;
  const threadsHidden = focused || !threadsVisible || narrow;

  return <section className={`workspace${focused ? " workspace-focused" : ""}`}>
    <header className="workspace-header" hidden={focused}>
      <h1>{workspace?.title ?? "Workspace"}</h1>
      <Button type="button" className="side-toggle" aria-pressed={side} onClick={() => setSide(!side)} hidden={route.view !== "conversation"}>
        {side ? "Hide material" : "Material beside"}
      </Button>
      <nav aria-label="Workspace views" className="tabs">
        {tabs.map((tab) => <Link key={tab.id} to={tab.to} className="tab" aria-current={route.view === tab.id ? "page" : undefined}>{tab.label}</Link>)}
      </nav>
    </header>
    {error && <Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} />}
    <div hidden={focused}><ReturnBrief workspaceId={route.workspaceId} /></div>
    {/* Conversation and material stay mounted while you switch, so a running reply, the
        selected note, and the reader's scroll position all survive the switch. */}
    <div className={`workspace-body view-${route.view}${side ? " with-side" : ""}`} hidden={["practice", "decisions", "workshops"].includes(route.view)}>
    <div className={`conversation-area${threadsHidden ? " threads-hidden" : ""}`} hidden={route.view !== "conversation"}>
      {threadToggle}
      <ThreadList workspaceId={route.workspaceId} threads={threads} activeId={thread?.id ?? null} hidden={threadsHidden} />
      {narrow && threadsVisible && !focused && <Dialog title="Threads" sheet className="thread-drawer" onClose={() => setThreadsVisible(false)}>
        <ThreadList workspaceId={route.workspaceId} threads={threads} activeId={thread?.id ?? null} hidden={false} drawer onNavigate={() => setThreadsVisible(false)} />
      </Dialog>}
      {!thread && <div className="conversation-empty">{threads !== null && <div className="conversation-bar">{conversationActions}</div>}
      {threads === null && !error && <Loading />}
      {threads?.length === 0 && <EmptyState title="Start a thread">Ask a question about this subject, or name what you want to work on. Threads keep separate conversations in one workspace.</EmptyState>}
      {threads && threads.length > 0 && route.threadId && !thread && <EmptyState title="Thread not found">Pick another thread from the list.</EmptyState>}
      </div>}
      {conversationSeen && thread && <DsaConversation key={thread.id} thread={thread} providerMode={data.providerMode} active={route.view === "conversation"} onThreadsChanged={() => void load()}
        headerActions={conversationActions} contextLabel={focused ? workspace?.title ?? "Workspace" : undefined} />}
    </div>
    {(route.view === "material" || side || materialSeen) && <div className="material-area" hidden={focused || route.view !== "material" && !(route.view === "conversation" && side)}>
      <LibraryStudio workspaceId={route.workspaceId} noteId={noteId} showSources onOpen={setNoteId} />
    </div>}
    </div>
    {route.view === "practice" && <div className="practice-area"><PracticeView workspaceId={route.workspaceId} /></div>}
    {route.view === "workshops" && <div className="practice-area"><DeferredPanel name="workshops" load={loadWorkshops}>{({ WorkshopsView }) => <WorkshopsView workspaceId={route.workspaceId} />}</DeferredPanel></div>}
    {route.view === "decisions" && <div className="practice-area"><DeferredPanel name="decision journal" load={loadDecisions}>{({ DecisionsView }) => <DecisionsView workspaceId={route.workspaceId} />}</DeferredPanel></div>}
    <NewThreadDialog workspaceId={route.workspaceId} open={creating} onClose={() => setCreating(false)} onCreated={created => {
      setThreads(previous => previous?.some(item => item.id === created.id) ? previous : [...(previous ?? []), created]);
      navigate(paths.thread(route.workspaceId, created.id));
    }} />
  </section>;
}

function ThreadList({ workspaceId, threads, activeId, hidden, drawer, onNavigate }: { workspaceId: string; threads: Thread[] | null; activeId: string | null; hidden: boolean; drawer?: boolean; onNavigate?: () => void }) {
  const [filter, setFilter] = useState("");
  const [visibleCount, setVisibleCount] = useState(20);

  const matching = (threads ?? []).slice().reverse().filter(thread => thread.title.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase()));
  const visible = matching.slice(0, visibleCount);
  const selectedOutside = threads?.find(thread => thread.id === activeId && !visible.some(item => item.id === activeId));
  const shown = selectedOutside ? [...visible, selectedOutside] : visible;
  return <aside id={`threads-${workspaceId}${drawer ? "-drawer" : ""}`} className="thread-column" aria-label="Threads" hidden={hidden}>
    <h2 className="column-label">Threads</h2>
    {(threads?.length ?? 0) > 20 && <div>
      <Field label="Find loaded threads"><input value={filter} onChange={event => { setFilter(event.target.value); setVisibleCount(20); }} /></Field>
      <p className="muted" role="status">Showing {visible.length} of {matching.length} matching threads · {threads?.length} loaded.{selectedOutside ? " Selected thread kept below." : ""}</p>
      {matching.length === 0 && <p>No loaded threads match this name.</p>}
    </div>}
    {!!threads?.length && <ul className="thread-list">
      {shown.map((thread) => <li key={thread.id}>
        <Link to={paths.thread(workspaceId, thread.id)} onClick={onNavigate} className="thread-link" title={thread.title} aria-current={thread.id === activeId ? "page" : undefined}>
          <span>{thread.title}</span><small>{ROLE_LABELS[thread.role]}</small>
        </Link>
      </li>)}
    </ul>}
    {matching.length > visibleCount && <Button onClick={() => setVisibleCount(count => count + 20)}>Show more loaded threads</Button>}
  </aside>;
}
