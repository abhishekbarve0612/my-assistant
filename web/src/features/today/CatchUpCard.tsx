import { useEffect, useState } from "react";
import { ApiError, dismissCatchUp, dismissCatchUpItem, getCatchUp, listActions, shrinkAction, transitionAction } from "../../api/client";
import type { Action, CatchUpCard as Card, CatchUpItem } from "../../api/contracts";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { addDays, useOwnerTime } from "./useLocalDate";

/**
 * Reminders that went by while the owner was away, gathered into one card. Each action can be
 * made smaller, moved, or dropped; nothing is carried over as debt.
 */
export function CatchUpCard({ onChanged }: { onChanged: () => void }) {
  const clock = useOwnerTime();
  const [card, setCard] = useState<Card | null>(null);
  const [actions, setActions] = useState<Map<string, Action>>(new Map());
  const [handled, setHandled] = useState<Map<string, string>>(new Map());
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getCatchUp().then(async (found) => {
      if (!found) return;
      const all = found.items.some((i) => i.target_kind === "action") ? await listActions() : [];
      if (!live) return;
      setActions(new Map(all.map((a) => [a.id, a])));
      setCard(found);
    }).catch(() => { /* Today still works without the card. */ });
    return () => { live = false; };
  }, []);

  if (!card || card.items.length === handled.size) return null;

  const mark = (item: CatchUpItem, note: string) => setHandled((previous) => new Map(previous).set(item.reminder_id, note));

  const act = async (item: CatchUpItem, choice: "shrink" | "defer" | "drop") => {
    const action = actions.get(item.target_id);
    if (!action || choice === "defer" && !clock.today) return;
    setError(null);
    try {
      const next = choice === "shrink" ? await shrinkAction(action)
        : choice === "defer" ? await transitionAction(action, "deferred", undefined, addDays(clock.today!, 1))
        : await transitionAction(action, "dropped");
      setActions((previous) => new Map(previous).set(next.id, next));
      mark(item, choice === "shrink" ? `Now: ${next.title}` : choice === "defer" ? "Moved to tomorrow" : "Dropped");
      onChanged();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Try again.");
    }
  };

  const dismiss = async (item: CatchUpItem) => {
    setError(null);
    try { await dismissCatchUpItem(card.id, item.reminder_id); mark(item, "Dismissed"); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't dismiss that. Try again."); }
  };

  const clear = async () => {
    try { await dismissCatchUp(card.id); setCard(null); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't clear the card."); }
  };

  return <section className="card catch-up" aria-labelledby="catch-up-heading">
    <div className="card-head">
      <h2 id="catch-up-heading">While you were away</h2>
      <Button type="button" onClick={() => void clear()}>Clear</Button>
    </div>
    <p className="muted">A few reminders went by. Pick what fits now; nothing carries over unless you choose it.</p>
    <ul className="catch-up-list">
      {card.items.map((item) => {
        const action = actions.get(item.target_id);
        const done = handled.get(item.reminder_id);
        return <li key={item.reminder_id} aria-label={item.title}>
          <span className="catch-up-title">{item.title}</span>
          {done
            ? <span className="muted" role="status">{done}</span>
            : <span className="card-actions">
              {item.options.includes("shrink") && action?.smaller_version && <Button type="button" onClick={() => void act(item, "shrink")}>Do the smaller version</Button>}
              {item.options.includes("defer") && <Button type="button" disabled={!action || !clock.today} onClick={() => void act(item, "defer")}>Not today</Button>}
              {item.options.includes("drop") && <Button type="button" disabled={!action} onClick={() => void act(item, "drop")}>Drop</Button>}
              {item.options.includes("open") && <Link className="button button-outline" to={item.target_kind === "weekly_checkin" || !item.workspace_id ? "/me" : paths.workspace(item.workspace_id)}>Open</Link>}
              {item.options.includes("dismiss") && <Button type="button" onClick={() => void dismiss(item)}>Dismiss</Button>}
            </span>}
        </li>;
      })}
    </ul>
    {error && <p className="field-error" role="alert">{error}</p>}
    {clock.error && <p>{clock.error} <Button onClick={clock.reload}>Retry timezone</Button></p>}
  </section>;
}
