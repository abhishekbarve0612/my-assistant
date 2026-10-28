import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, listActions, transitionAction } from "../../api/client";
import type { Action, Workspace } from "../../api/contracts";

/** One read owner for the suggestion cards and their workspace shortcuts. */
export function useTodaySuggestions(workspaces: Workspace[] | null, refreshKey: string, onAccepted: () => void) {
  const [items, setItems] = useState<Action[] | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [decidedId, setDecidedId] = useState<string | null>(null);
  const reading = useRef(0);
  const writing = useRef(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; ++reading.current; }; }, []);
  const reload = useCallback(async () => {
    const request = ++reading.current;
    setReadError(null);
    try {
      const found = await listActions(undefined, "suggested");
      if (alive.current && reading.current === request) setItems(found.filter(a => !a.personal && !a.planned_on));
    } catch {
      if (alive.current && reading.current === request) setReadError("Couldn't load suggestions. Your existing plans are still available.");
    }
  }, []);
  useEffect(() => {
    if (workspaces?.length) void reload();
    return () => { ++reading.current; };
  }, [workspaces, refreshKey, reload]);

  const decide = async (action: Action, state: "accepted" | "dropped") => {
    if (writing.current || readError) return;
    writing.current = true; ++reading.current;
    setBusy(action.id); setError(null);
    try {
      const next = await transitionAction(action, state);
      if (!alive.current) return;
      setItems(previous => previous?.map(item => item.id === next.id ? next : item) ?? null);
      setDecidedId(next.id);
      if (state === "accepted") onAccepted();
    } catch (failure) {
      if (alive.current) setError(failure instanceof ApiError ? failure.message : "Couldn't save that. Check suggestions before trying again.");
    } finally {
      writing.current = false;
      if (alive.current) setBusy(null);
    }
  };
  const workspaceIds = new Set(workspaces?.map(w => w.id));
  return { items: items?.filter(item => workspaceIds.has(item.workspace_id)) ?? null, readError, error, busy, decidedId, reload, decide };
}

export type TodaySuggestions = ReturnType<typeof useTodaySuggestions>;
export const suggestionHeadingId = (id: string) => `today-suggestion-${encodeURIComponent(id)}`;
