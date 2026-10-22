import { useState, type FormEvent, type MouseEvent } from "react";
import { ApiError } from "../../api/client";
import type { LibraryNode, LibraryOperation, LibraryTree } from "../../api/contracts";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Icon } from "../../ui/Icon";
import { EmptyState, Notice, type NoticeState } from "../../ui/Notice";
import { findNode, folderChoices } from "./useLibrary";

export const KIND_LABEL = { folder: "Folder", study_guide: "Study guide", my_note: "My note" } as const;

/**
 * The workspace's folders, study guides, and my notes. Links use each note's stable href, so a
 * moved or renamed note keeps its URL.
 */
export function LibraryBrowser({ tree, selectedId, onOpen, apply, onNewNote }: {
  tree: LibraryTree;
  selectedId: string | null;
  /** When set, opening a note stays in the current view instead of following its link. */
  onOpen?: (id: string) => void;
  apply: (operation: LibraryOperation) => Promise<unknown>;
  onNewNote: (parentId: string | null) => void;
}) {
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [folderTitle, setFolderTitle] = useState<string | null>(null);
  const [showTrash, setShowTrash] = useState(false);
  const [busy, setBusy] = useState(false);

  const run = async (operation: LibraryOperation) => {
    setBusy(true); setNotice(null);
    try { await apply(operation); return true; }
    catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't change the library. Try again." });
      return false;
    } finally { setBusy(false); }
  };

  const createFolder = async (event: FormEvent) => {
    event.preventDefault();
    if (folderTitle?.trim() && await run({ type: "create_folder", title: folderTitle.trim() })) setFolderTitle(null);
  };

  return <div className="library-browser">
    <div className="library-toolbar">
      <Button type="button" variant="outline" onClick={() => onNewNote(null)}><Icon name="plus" size={18} />New note</Button>
      <Button type="button" onClick={() => setFolderTitle(folderTitle === null ? "" : null)} aria-expanded={folderTitle !== null}>New folder</Button>
    </div>
    {folderTitle !== null && <form className="inline-form compact" onSubmit={createFolder}>
      <label htmlFor="new-folder" className="sr-only">Folder name</label>
      <input id="new-folder" autoFocus placeholder="Folder name" maxLength={200} value={folderTitle} onChange={(e) => setFolderTitle(e.target.value)} />
      <Button type="submit" variant="primary" busy={busy} disabled={!folderTitle.trim()}>Create</Button>
    </form>}
    <Notice notice={notice} />
    <nav aria-label="Library contents">
      {tree.nodes.length === 0
        ? <EmptyState title="Nothing in this library yet">Write a note in your own words, or ask the assistant for a study guide in the conversation.</EmptyState>
        : <NodeList nodes={tree.nodes} tree={tree} selectedId={selectedId} onOpen={onOpen} run={run} busy={busy} />}
    </nav>
    {tree.trash.length > 0 && <div className="trash">
      <Button type="button" onClick={() => setShowTrash(!showTrash)} aria-expanded={showTrash}>Trash ({tree.trash.length})</Button>
      {showTrash && <ul className="trash-list">
        {tree.trash.map((item) => <li key={item.id}>
          <span>{item.title}<small>{KIND_LABEL[item.kind]}{item.kind === "folder" ? ` · ${item.notes} note${item.notes === 1 ? "" : "s"}` : ""}</small></span>
          <Button type="button" variant="outline" disabled={busy} onClick={() => void run({ type: "restore", node_id: item.id })} aria-label={`Restore ${item.title}`}>Restore</Button>
        </li>)}
      </ul>}
    </div>}
  </div>;
}

interface ListProps {
  nodes: LibraryNode[];
  tree: LibraryTree;
  selectedId: string | null;
  onOpen?: (id: string) => void;
  run: (operation: LibraryOperation) => Promise<boolean>;
  busy: boolean;
}

function NodeList(props: ListProps) {
  return <ul className="node-list">
    {props.nodes.map((node) => <NodeItem key={node.id} node={node} {...props} />)}
  </ul>;
}

function NodeItem({ node, ...props }: ListProps & { node: LibraryNode }) {
  const [open, setOpen] = useState(true);
  const [actions, setActions] = useState(false);
  const icon = node.kind === "folder" ? "workspace" : node.kind === "study_guide" ? "library" : "thread";
  const follow = (event: MouseEvent<HTMLAnchorElement>) => {
    if (!props.onOpen || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    props.onOpen(node.id);
  };

  return <li className={`node node-${node.kind}`}>
    <div className="node-row">
      {node.kind === "folder"
        ? <button type="button" className="node-link" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name="chevron" size={16} style={{ transform: open ? undefined : "rotate(-90deg)" }} />
          <Icon name={icon} size={18} /><span className="node-title">{node.title}</span>
        </button>
        : <Link to={node.href} className="node-link" aria-current={node.id === props.selectedId ? "page" : undefined} onClick={follow}>
          <Icon name={icon} size={18} />
          <span className="node-title">{node.title}</span>
          <span className={`kind-badge kind-${node.kind}`}>{KIND_LABEL[node.kind]}</span>
        </Link>}
      <Button type="button" className="icon-button node-more" aria-label={`Actions for ${node.title}`} aria-expanded={actions} onClick={() => setActions(!actions)}>
        <Icon name="settings" size={18} />
      </Button>
    </div>
    {actions && <NodeActions node={node} tree={props.tree} run={props.run} busy={props.busy} onDone={() => setActions(false)} />}
    {node.kind === "folder" && open && !!node.children?.length && <NodeList {...props} nodes={node.children} />}
  </li>;
}

function NodeActions({ node, tree, run, busy, onDone }: { node: LibraryNode; tree: LibraryTree; run: ListProps["run"]; busy: boolean; onDone: () => void }) {
  const place = findNode(tree.nodes, node.id);
  const [title, setTitle] = useState(node.title);
  const [target, setTarget] = useState(place?.parent?.id ?? "");
  const index = place?.siblings.findIndex((n) => n.id === node.id) ?? 0;
  const count = place?.siblings.length ?? 1;
  const choices = folderChoices(tree.nodes, node.id);
  const done = async (operation: LibraryOperation) => { if (await run(operation)) onDone(); };

  return <div className="node-actions">
    <form className="inline-form compact" onSubmit={(e) => { e.preventDefault(); if (title.trim() && title !== node.title) void done({ type: "rename", node_id: node.id, title: title.trim() }); }}>
      <label htmlFor={`rename-${node.id}`} className="sr-only">Rename</label>
      <input id={`rename-${node.id}`} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
      <Button type="submit" variant="outline" disabled={busy || !title.trim() || title === node.title}>Rename</Button>
    </form>
    <form className="inline-form compact" onSubmit={(e) => { e.preventDefault(); void done({ type: "move", node_id: node.id, parent_id: target || null }); }}>
      <label htmlFor={`move-${node.id}`} className="sr-only">Move to</label>
      <select id={`move-${node.id}`} value={target} onChange={(e) => setTarget(e.target.value)}>
        <option value="">Top level</option>
        {choices.map((choice) => <option key={choice.id} value={choice.id}>{" ".repeat(choice.depth)}{choice.title}</option>)}
      </select>
      <Button type="submit" variant="outline" disabled={busy || target === (place?.parent?.id ?? "")}>Move</Button>
    </form>
    <div className="card-actions">
      <Button type="button" disabled={busy || index === 0} onClick={() => void run({ type: "reorder", node_id: node.id, position: index - 1 })}>Move up</Button>
      <Button type="button" disabled={busy || index >= count - 1} onClick={() => void run({ type: "reorder", node_id: node.id, position: index + 1 })}>Move down</Button>
      <Button type="button" disabled={busy} onClick={() => void done({ type: "trash", node_id: node.id })}>Move to trash</Button>
    </div>
  </div>;
}
