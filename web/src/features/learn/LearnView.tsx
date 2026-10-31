import { useState } from "react";
import { Link, paths, useSearch } from "../../router";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { Icon, type IconName } from "../../ui/Icon";
import { MapPanel } from "../maps/MapPanel";
import { ActiveProjectSession } from "../projects/ActiveProjectSession";
import type { ShellData } from "../workspaces/WorkspaceShell";

/** Optional native activity shortcuts; opening the page never starts learning work. */
export function LearnView({ data }: { data: ShellData }) {
  const [chosen, setWorkspaceId] = useState("");
  const linked = new URLSearchParams(useSearch());
  const workspaceId = chosen || linked.get("workspace") || (data.workspaces?.length === 1 ? data.workspaces[0].id : "");
  const workspace = data.workspaces?.find((w) => w.id === workspaceId);
  const query = workspace ? new URLSearchParams({ workspace: workspace.id }).toString() : "";
  const activities: { category: string; icon: IconName; title: string; description: string; action: string; href: string | null }[] = [
    { category: "logic", icon: "pen", title: "Solve a DSA problem", description: "Work through a data structures or algorithms problem, explain your approach and review your answer.", action: "Open DSA setup", href: workspace ? paths.dsaSetup(workspace.id) : null },
    { category: "conversation", icon: "thread", title: "Rehearse an interview", description: "Practise answering out loud or in writing with a focused interview session.", action: "Open interview setup", href: workspace ? `${paths.interview}?${query}` : null },
    { category: "project", icon: "workspace", title: "Build a project task", description: "Apply a pattern in a real practice codebase. The assistant can suggest a task when it fits your learning.", action: "Explore project tasks", href: workspace ? `/projects?${query}` : null },
    { category: "lab", icon: "settings", title: "Explore scenario labs", description: "Predict an outcome, change the settings and explicitly run a fixed-rule experiment. Keep the assumptions in view.", action: "Open scenario labs", href: workspace ? paths.lab(workspace.id, "") : null },
    { category: "workshop", icon: "library", title: "Follow a workshop", description: "Follow guided steps and review your submitted work within a workspace.", action: "Open workshops", href: workspace ? paths.view(workspace.id, "workshops") : null },
  ];
  return <section className="page learning-page" aria-labelledby="learn-title">
    <header className="page-header"><h1 id="learn-title">Learning activities</h1><p>Choose a workspace, then a way to practise. Opening an activity takes you to setup.</p></header>
    <section className="learning-context" aria-label="Choose learning context">
      <div className="learning-context-heading"><Icon name="workspace" /><div><h2>Your learning workspace</h2><p>Keep conversations, material and practice together around one subject.</p></div></div>
      <Notice notice={data.workspacesError ? { message: data.workspacesError, action: { label: "Retry workspaces", run: () => void data.reloadWorkspaces() } } : null} />
      {data.workspaces === null && !data.workspacesError && <Loading label="Loading workspaces…" />}
      <Field label="Learning workspace"><select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}><option value="">Choose a workspace</option>{workspaceId && !workspace && <option value={workspaceId} disabled>Workspace unavailable</option>}{data.workspaces?.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}</select></Field>
      {data.workspaces?.length === 0 && <p><Link to="/workspaces">Create a workspace</Link> to keep your learning work together.</p>}
      {workspace ? <p><Link className="button button-primary" to={paths.workspace(workspace.id)}><Icon name="thread" size={18} />Open workspace conversation</Link></p> : <p className="muted">Choose a workspace to open an activity with the right learning context.</p>}
    </section>
    {workspace && <MapPanel key={workspace.id} workspaceId={workspace.id} focusTopic={linked.get("workspace") === workspace.id ? linked.get("topic") : null} />}
    <ActiveProjectSession hideWhenEmpty />
    <section className="today-section learning-activities" aria-label="Native learning activities"><h2>Choose how to practise</h2><div className="activity-grid">{activities.map((activity) => <article className="card activity-card" data-activity={activity.category} key={activity.title}>
      <div className="activity-heading"><span className="activity-icon"><Icon name={activity.icon} size={24} /></span><h3>{activity.title}</h3></div>
      <p>{activity.description}</p>{activity.href && <Link className="button button-outline" to={activity.href}>{activity.action}<Icon name="arrow" size={16} /></Link>}
    </article>)}</div></section>
    <details className="learning-help"><summary>Which activity should I choose?</summary><p>A conversation helps you understand or plan. An attempt records your own answer and its feedback. A workshop breaks a task into guided steps. A project task gives you a copied code folder to work in. A debrief helps you look back at a real event and decide what to practise next.</p><p>Use Tab and Shift+Tab to move between controls. Escape closes app dialogs. In chat, Enter sends and Shift+Enter adds a line; text composition stays in the editor.</p></details>
  </section>;
}
