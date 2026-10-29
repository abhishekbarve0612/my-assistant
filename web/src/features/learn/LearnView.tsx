import { useState } from "react";
import { Link, paths, useSearch } from "../../router";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { MapPanel } from "../maps/MapPanel";
import { ActiveProjectSession } from "../projects/ActiveProjectSession";
import type { ShellData } from "../workspaces/WorkspaceShell";

/** Optional native activity shortcuts; opening the page never starts learning work. */
export function LearnView({ data }: { data: ShellData }) {
  const [chosen, setWorkspaceId] = useState("");
  // A link to a topic (from a note or the graph) names its workspace and the topic to open.
  const linked = new URLSearchParams(useSearch());
  // With a single workspace there is nothing to choose, so it is picked for you.
  const workspaceId = chosen || linked.get("workspace") || (data.workspaces?.length === 1 ? data.workspaces[0].id : "");
  const workspace = data.workspaces?.find((w) => w.id === workspaceId);
  const query = workspace ? new URLSearchParams({ workspace: workspace.id }).toString() : "";
  const activities = [
    { title: "Solve a DSA problem", description: "Work through a data structures or algorithms problem, explain your approach and review your answer.", href: workspace ? paths.dsaSetup(workspace.id) : null },
    { title: "Rehearse an interview", description: "Practise answering out loud or in writing with a focused interview session.", href: workspace ? `${paths.interview}?${query}` : null },
    { title: "Build a project task", description: "Apply a pattern in a real practice codebase. The assistant can suggest a task when it fits your learning.", href: workspace ? `/projects?${query}` : null },
    { title: "Explore scenario labs", description: "Predict an outcome, change the settings and explicitly run a fixed-rule experiment. Keep the assumptions in view.", href: workspace ? paths.lab(workspace.id, "") : null },
    { title: "Follow a workshop", description: "Follow guided steps and review your submitted work within a workspace.", href: workspace ? paths.view(workspace.id, "workshops") : null },
  ];
  return <section className="page" aria-labelledby="learn-title">
    <header className="page-header"><h1 id="learn-title">Learning activities</h1><p>Start with a conversation about what you're learning. When a focused activity would help, you can open one here. Choosing an activity opens its setup; it doesn't start a session.</p></header>
    <details className="today-section"><summary>Which activity should I choose?</summary><p>A conversation helps you understand or plan. An attempt records your own answer and its feedback. A workshop breaks a task into guided steps. A project task gives you a copied code folder to work in. A debrief helps you look back at a real event and decide what to practise next.</p><p>Use Tab and Shift+Tab to move between controls. Escape closes app dialogs. In chat, Enter sends and Shift+Enter adds a line; text composition stays in the editor.</p></details>
    <ActiveProjectSession hideWhenEmpty />
    <section className="today-section" aria-label="Choose learning context"><h2>Your learning workspace</h2><p>A workspace keeps conversations and learning work together around a topic or goal.</p>
      <Notice notice={data.workspacesError ? { message: data.workspacesError, action: { label: "Retry workspaces", run: () => void data.reloadWorkspaces() } } : null} />
      {data.workspaces === null && !data.workspacesError && <Loading label="Loading workspaces…" />}
      <Field label="Learning workspace"><select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}><option value="">Choose a workspace</option>{workspaceId && !workspace && <option value={workspaceId} disabled>Workspace unavailable</option>}{data.workspaces?.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}</select></Field>
      {data.workspaces?.length === 0 && <p><Link to="/workspaces">Create a workspace</Link> to keep your learning work together.</p>}
      {workspace ? <p><Link className="button button-primary" to={paths.workspace(workspace.id)}>Open workspace conversation</Link></p> : <p className="muted">Choose a workspace to open an activity with the right learning context.</p>}
    </section>
    {workspace && <MapPanel key={workspace.id} workspaceId={workspace.id} focusTopic={linked.get("workspace") === workspace.id ? linked.get("topic") : null} />}
    <section className="today-section" aria-label="Native learning activities"><h2>Choose how to practise</h2><div className="card-list">{activities.map((activity) => <article className="card" key={activity.title}><h3>{activity.title}</h3><p>{activity.description}</p>{activity.href ? <Link className="button button-outline" to={activity.href}>{activity.title}</Link> : <p className="muted">Choose a learning workspace above.</p>}</article>)}</div></section>
  </section>;
}
