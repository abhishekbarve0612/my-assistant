import { Link, paths } from "../../router";
import { Icon } from "../../ui/Icon";
import { EmptyState, Loading } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";

/**
 * Today brings learning and personal items together. Commissions, recall, reminders, and the
 * resume card arrive with plan Task 20; until then it offers a way back into each workspace.
 */
export function TodayView({ data }: { data: ShellData }) {
  const date = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" }).format(new Date());
  return <section className="page">
    <header className="page-header"><p className="eyebrow">{date}</p><h1>Today</h1></header>
    <section className="today-section" aria-labelledby="resume-heading">
      <h2 id="resume-heading">Pick up where you left off</h2>
      {data.workspaces === null && <Loading />}
      {data.workspaces?.length === 0 && <EmptyState title="Nothing to resume yet"
        action={<Link className="button button-primary" to="/workspaces">Start a workspace</Link>}>
        Make a workspace for what you're learning, then ask your first question.
      </EmptyState>}
      {!!data.workspaces?.length && <ul className="card-list">
        {data.workspaces.map((workspace) => <li key={workspace.id}>
          <Link className="card card-link" to={paths.workspace(workspace.id)}><Icon name="workspace" /><span>{workspace.title}</span></Link>
        </li>)}
      </ul>}
    </section>
    <section className="today-section" aria-labelledby="plan-heading">
      <h2 id="plan-heading">Today's plan</h2>
      <p className="muted">Daily commissions, recall questions, and personal suggestions will appear here, sized to the time you have.</p>
    </section>
  </section>;
}
