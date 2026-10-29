import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { noteLinks, workspaceGraph, type GraphDot, type LinkGraph, type NoteLinks } from "../../api/maps";
import { Link, navigate, paths } from "../../router";
import { Loading, Notice } from "../../ui/Notice";
import { GraphView } from "./GraphView";

/** Where a dot opens: a topic on the Learn page (unfolded to its level), a note, or the sources. */
export function openDot(dot: GraphDot, workspaceId: string, onOpenTopic?: (id: string) => void) {
  if (dot.kind === "topic" && dot.node_id) {
    if (onOpenTopic) onOpenTopic(dot.node_id);
    else navigate(topicHref(workspaceId, dot.node_id));
  } else if (dot.kind === "note" && dot.note_id) navigate(paths.note(dot.note_id));
  else if (dot.kind === "source") navigate(paths.view(workspaceId, "material"));
}

export const topicHref = (workspaceId: string, nodeId: string) => `/learn?${new URLSearchParams({ workspace: workspaceId, topic: nodeId })}`;

/** The workspace's whole graph, on the Learn page. */
export function MapGraph({ workspaceId, version, onOpenTopic }: { workspaceId: string; version: number; onOpenTopic: (id: string) => void }) {
  const [graph, setGraph] = useState<LinkGraph | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    workspaceGraph(workspaceId, undefined, controller.signal).then(setGraph).catch((failure) => {
      if (!controller.signal.aborted) setError(failure instanceof ApiError ? failure.message : "Couldn't draw the graph.");
    });
    return () => controller.abort();
  }, [workspaceId, version, retry]);
  if (error) return <Notice notice={{ message: error, action: { label: "Retry the graph", run: () => setRetry((v) => v + 1) } }} />;
  if (!graph) return <Loading label="Drawing the graph…" />;
  return <GraphView graph={graph} title="Graph of topics, notes and sources" onOpen={(dot) => openDot(dot, workspaceId, onOpenTopic)} />;
}

/** Under a note: its [[links]] (they open what they name), the topics it is about, and its small graph. */
export function NoteLinksPanel({ noteId, workspaceId, version }: { noteId: string; workspaceId: string; version?: number }) {
  const [found, setFound] = useState<NoteLinks | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    noteLinks(noteId, controller.signal).then(setFound).catch(() => setFound(null));
    return () => controller.abort();
  }, [noteId, version]);
  if (!found || (!found.links.length && !found.topics.length && found.graph.nodes.length <= 1)) return null;
  const href = (dot: GraphDot) => dot.kind === "topic" && dot.node_id ? topicHref(workspaceId, dot.node_id) : dot.kind === "note" && dot.note_id ? paths.note(dot.note_id) : null;
  return <section className="note-links today-section" aria-labelledby={`links-${noteId}`}>
    <h3 id={`links-${noteId}`}>Links</h3>
    {found.links.length > 0 && <p>In this note: {found.links.map((l, i) => {
      const to = href(l.target);
      return <span key={`${l.text}-${i}`}>{i > 0 && ", "}{to ? <Link to={to}>{l.text}</Link> : <span className="muted" title="No note or topic has this title yet">{l.text} (nothing yet)</span>}</span>;
    })}</p>}
    {found.topics.length > 0 && <p>Topics: {found.topics.map((t, i) => <span key={t.id}>{i > 0 && ", "}<Link to={href(t) ?? "/learn"}>{t.label}</Link>{t.why === "about" ? " (made for it)" : ""}</span>)}</p>}
    <p className="muted">Type [[a title]] in your own notes to link a note or a topic.</p>
    {found.graph.nodes.length > 1 && <GraphView small height={300} graph={found.graph} title="This note's neighbours" onOpen={(dot) => openDot(dot, workspaceId)} />}
  </section>;
}
