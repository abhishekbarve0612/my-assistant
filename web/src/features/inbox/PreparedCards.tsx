import { useCallback, useEffect, useState } from "react";
import { dismissPrepared, listPrepared } from "../../api/client";
import type { Prepared } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";

/**
 * Quiet cards: things prepared in the background for an active goal with work coming up.
 * They don't count toward the inbox badge, and dismissing one just hides it.
 */
export function PreparedCards({ workspaceId, compact }: { workspaceId?: string; compact?: boolean }) {
  const [items, setItems] = useState<Prepared[]>([]);
  const load = useCallback(() => { listPrepared(workspaceId).then(setItems, () => undefined); }, [workspaceId]);
  useEffect(() => { load(); }, [load]);
  if (!items.length) return null;

  const dismiss = (id: string) => {
    setItems((current) => current.filter((i) => i.id !== id));
    dismissPrepared(id).catch(() => load());
  };

  return <section className={`today-section prepared${compact ? " compact" : ""}`} aria-label="Prepared for you">
    <h3>Prepared for you</h3>
    <ul className="card-list single">{items.map((item) => <li key={item.id}>
      <article className="card prepared-card" aria-label={item.kind === "exercise" ? `Exercise: ${item.target_label}` : `Reference: ${item.result.title}`}>
        <p className="eyebrow">{item.goal_title ? `For ${item.goal_title}` : "For an active goal"}{item.action_title ? ` · ${item.action_title}` : ""}</p>
        {item.kind === "exercise"
          ? <p>An exercise is ready for a mistake that keeps coming back: <strong>{item.target_label}</strong></p>
          : <>
            <p>From your library: <strong>{item.result.title}</strong>{item.result.heading ? ` · ${item.result.heading}` : ""}</p>
            {item.result.excerpt && <p className="muted prepared-excerpt">{item.result.excerpt}</p>}
          </>}
        <div className="card-actions">
          <Link className="button button-outline" to={paths.view(item.workspace_id, item.kind === "exercise" ? "practice" : "material")}>
            {item.kind === "exercise" ? "Open practice" : "Open material"}
          </Link>
          <Button type="button" onClick={() => dismiss(item.id)}>Dismiss</Button>
        </div>
      </article>
    </li>)}</ul>
  </section>;
}
