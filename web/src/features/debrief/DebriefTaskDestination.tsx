import type { DebriefTask } from "../../api/debrief";
import { Link, paths } from "../../router";
export function DebriefTaskDestination({ task }: { task: Pick<DebriefTask, "workspace_id" | "refs"> }) {
  const ref = task.refs.find((r) => ["dsa_problem", "interview_question", "misconception", "recall_item", "lab", "note"].includes(r.kind));
  if (ref?.kind === "note") return <Link className="button button-outline" to={paths.note(ref.id)}>Open note</Link>;
  if (!task.workspace_id) return <p className="muted">No learning workspace is attached to this task.</p>;
  if (ref?.kind === "lab") return <Link className="button button-outline" to={paths.lab(task.workspace_id, ref.id)}>Open scenario lab</Link>;
  const base = paths.view(task.workspace_id, "practice");
  const destination = ref?.kind === "dsa_problem" ? paths.dsaSetup(task.workspace_id, ref.id)
    : ref?.kind === "interview_question" ? `/interview?${new URLSearchParams({ workspace: task.workspace_id, question: ref.id })}`
    : ref?.kind === "misconception" || ref?.kind === "recall_item" ? `${base}?${new URLSearchParams({ [ref.kind === "recall_item" ? "recall" : "misconception"]: ref.id })}` : base;
  return <Link className="button button-outline" to={destination}>{ref?.kind === "interview_question" ? "Practise this question" : ref?.kind === "misconception" ? "Open repair practice" : ref?.kind === "recall_item" ? "Open recall question" : "Open practice"}</Link>;
}
