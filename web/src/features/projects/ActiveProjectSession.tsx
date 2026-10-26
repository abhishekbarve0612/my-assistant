import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { listProjectSessions, type ProjectSession } from "../../api/projectPractice";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Loading } from "../../ui/Notice";

/** Read-only discovery. A workspace filter must never expose another workspace's task. */
export function ActiveProjectSession({ workspaceId, hideWhenEmpty = false }: { workspaceId?: string; hideWhenEmpty?: boolean }) {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<{ workspaceId?: string; session: ProjectSession | null; error: boolean; missing: boolean } | null>(null);
  useEffect(() => {
    const controller = new AbortController(); setResult(null);
    listProjectSessions(controller.signal).then(({ active }) => {
      if (!controller.signal.aborted) setResult({ workspaceId, session: active?.state === "active" && (workspaceId === undefined || active.workspace_id === workspaceId) ? active : null, error: false, missing: false });
    }, (error: unknown) => {
      if (!controller.signal.aborted) setResult({ workspaceId, session: null, error: !(error instanceof ApiError && error.status === 404), missing: error instanceof ApiError && error.status === 404 });
    });
    return () => controller.abort();
  }, [workspaceId, version]);
  if (result?.workspaceId !== workspaceId || !result) return <Loading label="Checking active project task…" />;
  if (result.missing) return null;
  if (hideWhenEmpty && !result.error && !result.session) return null;
  return <section className="card active-project-session" aria-label="Active project task">
    {result.error ? <p role="status">Couldn't check active project tasks.</p> : result.session ? <><h3>Active project task</h3><p>{result.session.title}</p><Link to={paths.projectSession(result.session.id)}>Continue {result.session.title}</Link></> : <p className="muted">{workspaceId ? "No active project task in this workspace." : "No active project task."}</p>}
    <Button onClick={() => setVersion((v) => v + 1)}>Refresh active project task</Button>
  </section>;
}
