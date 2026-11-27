import { createElement, useSyncExternalStore, type AnchorHTMLAttributes, type MouseEvent } from "react";

/**
 * A small path router. URLs are stable paths so refresh and back/forward restore the view and
 * library links (`/library/notes/{id}`) keep working after a note moves.
 */

const CHANGE = "assistant:navigate";

function subscribe(listener: () => void) {
  window.addEventListener("popstate", listener);
  window.addEventListener("hashchange", listener);
  window.addEventListener(CHANGE, listener);
  return () => {
    window.removeEventListener("popstate", listener);
    window.removeEventListener("hashchange", listener);
    window.removeEventListener(CHANGE, listener);
  };
}

export function usePath(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}

export function useFragment(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}

export function useSearch(): string {
  return useSyncExternalStore(subscribe, () => window.location.search);
}

export function navigate(path: string, { replace = false } = {}) {
  if (path === `${window.location.pathname}${window.location.search}${window.location.hash}`) return;
  if (replace) window.history.replaceState(null, "", path);
  else window.history.pushState(null, "", path);
  window.dispatchEvent(new Event(CHANGE));
}

export type Route =
  | { area: "notebooks"; pageId: string | null }
  | { area: "write" }
  | { area: "letter"; letterId: string }
  | { area: "correspondents"; correspondentId: string | null }
  | { area: "projects"; sessionId: string | null }
  | { area: "today" }
  | { area: "study_coach" }
  | { area: "chat" }
  | { area: "learn" }
  | { area: "notes" }
  | { area: "workspaces" }
  | { area: "workspace"; workspaceId: string; view: "conversation" | "material" | "practice" | "decisions" | "workshops"; threadId: string | null }
  | { area: "library"; noteId: string | null; folderId: string | null }
  | { area: "me" }
  | { area: "onboarding" }
  | { area: "inbox" }
  | { area: "interview"; view: "home" | "questions"; sessionId: null }
  | { area: "interview"; view: "jobs"; sessionId: null; prepId: string | null }
  | { area: "interview"; view: "session"; sessionId: string }
  | { area: "dsa"; threadId: string | null }
  | { area: "settings" }
  | { area: "missing" };

export function parseRoute(path: string): Route {
  let parts: string[];
  try { parts = path.split("/").filter(Boolean).map(decodeURIComponent); }
  catch { return { area: "missing" }; }
  const [first, second, third, fourth] = parts;
  switch (first) {
    case "notebooks": return {area:"notebooks",pageId:second==="pages"&&third?third:null};
    case "write": return { area: "write" };
    case "letters":
      if (second === "correspondents") return { area: "correspondents", correspondentId: third ?? null };
      return second ? { area: "letter", letterId: second } : { area: "inbox" };
    case "projects": return { area: "projects", sessionId: second === "sessions" && third ? third : null };
    case undefined:
    case "today":
      return { area: "today" };
    case "study-coach":
      return { area: "study_coach" };
    case "workspaces":
      if (!second) return { area: "workspaces" };
      if (third === "threads" && fourth) return { area: "workspace", workspaceId: second, view: "conversation", threadId: fourth };
      if (third === "material" || third === "practice" || third === "decisions" || third === "workshops") return { area: "workspace", workspaceId: second, view: third, threadId: null };
      return { area: "workspace", workspaceId: second, view: "conversation", threadId: null };
    case "library":
      return { area: "library", noteId: second === "notes" && third ? third : null, folderId: second === "folders" && third ? third : null };
    case "interview":
      if (second === "questions") return { area: "interview", view: "questions", sessionId: null };
      if (second === "jobs") return { area: "interview", view: "jobs", sessionId: null, prepId: third ?? null };
      if (second === "sessions" && third) return { area: "interview", view: "session", sessionId: third };
      return { area: "interview", view: "home", sessionId: null };
    case "dsa":
      return { area: "dsa", threadId: second === "threads" && third ? third : null };
    case "chat":
    case "learn":
    case "notes":
    case "me":
    case "onboarding":
    case "inbox":
    case "settings":
      return { area: first };
    default:
      return { area: "missing" };
  }
}

export const paths = {
  notes: "/notes",
  projectSession: (id: string) => `/projects/sessions/${encodeURIComponent(id)}`,
  lab: (workspaceId: string, labId: string, runId?: string) => `${paths.view(workspaceId, "practice")}?${new URLSearchParams({ lab: labId, ...(runId ? { run: runId } : {}) })}`,
  chat: "/chat",
  interviewFor: (workspaceId: string) => `/interview?${new URLSearchParams({ workspace: workspaceId })}`,
  dsa: "/dsa",
  dsaThread: (threadId: string) => `/dsa/threads/${encodeURIComponent(threadId)}`,
  dsaSetup: (workspaceId: string, problemId?: string) => `/dsa?${new URLSearchParams({ workspace: workspaceId, ...(problemId ? { problem: problemId } : {}) })}`,
  workspace: (id: string) => `/workspaces/${encodeURIComponent(id)}`,
  thread: (workspaceId: string, threadId: string) => `/workspaces/${encodeURIComponent(workspaceId)}/threads/${encodeURIComponent(threadId)}`,
  view: (workspaceId: string, view: "material" | "practice" | "decisions" | "workshops") => `/workspaces/${encodeURIComponent(workspaceId)}/${view}`,
  note: (id: string) => `/library/notes/${encodeURIComponent(id)}`,
  noteReview: (noteId: string, reviewId: string, markId?: string) => `/library/notes/${encodeURIComponent(noteId)}?${new URLSearchParams({ review: reviewId, ...(markId ? { mark: markId } : {}) })}`,
  interview: "/interview",
  studyCoach: "/study-coach",
  questions: "/interview/questions",
  interviewSession: (id: string) => `/interview/sessions/${encodeURIComponent(id)}`,
  jobPreps: "/interview/jobs",
  jobPrep: (id: string) => `/interview/jobs/${encodeURIComponent(id)}`,
};

/** An anchor that navigates in-app, keeping modified clicks (new tab, etc.) native. */
export function Link({ to, onClick, ...props }: AnchorHTMLAttributes<HTMLAnchorElement> & { to: string }) {
  const handle = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(to);
  };
  return createElement("a", { ...props, href: to, onClick: handle });
}
