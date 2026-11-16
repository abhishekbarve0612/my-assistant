import { useEffect, useState } from "react";
import type { Editor } from "@tiptap/react";
import type {
  PageState,
  SelectionTarget,
  NotebookDocument,
} from "../../api/notebooksTypes";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";
import { useConversationLayout } from "../workspaces/ConversationLayout";
import { NotebookEditor } from "./NotebookEditor";
import { NotebookToolbar } from "./NotebookToolbar";
import { NotebookAnnotations } from "./NotebookAnnotations";
import { NotebookSources } from "./NotebookSources";
import { NotebookAssistance } from "./NotebookAssistance";
import { NotebookPresentation } from "./NotebookPresentation";
import { NotebookStudy } from "./NotebookStudy";
import { getNotebookPage, restoreNotebookRevision } from "../../api/notebooks";
import { getLibrary, applyLibraryOperation } from "../../api/client";
import { Dialog } from "../../ui/Dialog";
import { navigate } from "../../router";
import { blockId } from "./document";
import { useNotebookDraft } from "./useNotebookDraft";
export function NotebookPage({
  ownerId,
  workspaceId,
  pageId,
  parentId,
  onCommitted,
}: {
  ownerId: string;
  workspaceId: string;
  pageId: string;
  parentId: string | null;
  onCommitted: (s: PageState) => void;
}) {
  const draft = useNotebookDraft(
    ownerId,
    workspaceId,
    pageId,
    parentId,
    onCommitted,
  );
  const [editor, setEditor] = useState<Editor | null>(null),
    [formatting, setFormatting] = useState(() => window.innerWidth > 700),
    [selection, setSelection] = useState<SelectionTarget | null>(null),
    [panel, setPanel] = useState<
      "annotations" | "sources" | "assistant" | "study" | null
    >(null),
    [notice, setNotice] = useState<string | null>(null),
    [history, setHistory] = useState<PageState["revisions"] | null>(null),
    [restoreId, setRestoreId] = useState<string | null>(null),
    [location, setLocation] = useState(""),
    [moveOpen, setMoveOpen] = useState(false),
    [folders, setFolders] = useState<{ id: string; title: string }[]>([]),
    [trashConfirm, setTrashConfirm] = useState(false),
    [anchorChange,setAnchorChange]=useState<NotebookDocument|null>(null);
  const layout = useConversationLayout();
  useEffect(() => {
    const copy = new URLSearchParams(window.location.search).get("copy");
    if (!copy || !draft.ready) return;
    const raw = sessionStorage.getItem(`assistant:notebook:copy:${copy}`);
    if (raw) {
      draft.update(JSON.parse(raw));
      sessionStorage.removeItem(`assistant:notebook:copy:${copy}`);
    }
  }, [draft.ready]);
  const openMove = () => {
    void getLibrary(workspaceId).then((tree) => {
      const all: { id: string; title: string }[] = [];
      const visit = (nodes: typeof tree.nodes) =>
        nodes.forEach((n) => {
          if (n.kind === "folder") {
            all.push({ id: n.id, title: n.title });
            visit(n.children ?? []);
          }
        });
      visit(tree.nodes);
      setFolders(all);
      setMoveOpen(true);
    });
  };
  const update = (next: NotebookDocument, contentOnly = false, anchorChoice?:"detach"|"remove") => {
    if (contentOnly)
      next = { ...draft.state.current.document, content: next.content };
    const ids = new Set<string>();
    const visit = (n: NotebookDocument["content"]) => {
      if (n.attrs?.block_id) ids.add(String(n.attrs.block_id));
      n.content?.forEach(visit);
    };
    visit(next.content);
    if(!anchorChoice&&next.annotations.some(a=>a.anchor&&!ids.has(a.anchor.block_id))){setAnchorChange(next);return;}
    if(anchorChoice==="remove")next={...next,annotations:next.annotations.filter(a=>!a.anchor||ids.has(a.anchor.block_id))};
    next = {
      ...next,
      origins:next.origins.map(o=>({...o,block_ids:o.block_ids.filter(id=>ids.has(id)),owner_edited:true})),
      annotations: next.annotations.map((a) =>
        a.anchor && !ids.has(a.anchor.block_id) ? { ...a, anchor: null } : a,
      ),
    };
    draft.update(next);
  };
  return (
    <div className="nb-page">
      <header className="nb-page-tools">
        <span
          role="status"
          className={`nb-save-status ${draft.status === "Conflict" ? "nb-warning" : ""}`}
        >
          {draft.status}
        </span>
        <div>
          <NotebookPresentation pageId={pageId} flush={draft.flush} />
          <Button
            type="button"
            variant="outline"
            onClick={() => layout.setFocused(!layout.focused)}
          >
            {layout.focused ? "Exit focus" : "Focus"}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              setPanel(panel === "annotations" ? null : "annotations")
            }
          >
            Margin notes
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setPanel(panel === "sources" ? null : "sources")}
          >
            Sources
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setPanel(panel === "assistant" ? null : "assistant")}
          >
            Assistant
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setPanel(panel === "study" ? null : "study")}
          >
            Study
          </Button>
          <Button
            type="button"
            onClick={() =>
              void draft
                .flush()
                .then(() => setNotice("Revision saved."))
                .catch(() => {})
            }
          >
            Save revision
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              void getNotebookPage(pageId)
                .then((p) => setHistory(p.revisions ?? []))
                .catch((e) => setNotice(e.message))
            }
          >
            History
          </Button>
          <Button type="button" variant="outline" onClick={openMove}>
            Move
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setTrashConfirm(true)}
          >
            Trash
          </Button>
        </div>
      </header>
      {draft.error && (
        <Notice
          notice={{
            message: draft.error,
            action: {
              label: "Retry saved request",
              run: () => void draft.retry().catch(() => {}),
            },
          }}
        />
      )}
      {notice && <p role="status">{notice}</p>}
      {draft.status === "Conflict" && (
        <div className="nb-conflict">
          <p>
            Your local writing is preserved. Open the latest host version
            separately to compare, or save this branch as another page.
          </p>
          <a
            href={`/notebooks/pages/${pageId}?workspace=${workspaceId}`}
            target="_blank"
            rel="noreferrer"
          >
            Compare host version in another tab
          </a>
          <Button
            type="button"
            onClick={() => {
              const id = blockId();
              const key = `assistant:notebook:copy:${id}`;
              sessionStorage.setItem(key, JSON.stringify(draft.document));
              navigate(
                `/notebooks/pages/${id}?workspace=${workspaceId}&copy=${id}`,
              );
            }}
          >
            Save writing as a separate page
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => void draft.recoverLatest()}
          >
            Use latest host version
          </Button>
        </div>
      )}
      {!draft.ready ? (
        <p role="status">Opening your page…</p>
      ) : draft.readOnly ? (
        <div>
          <h2>Read-only document</h2>
          <p>This document uses a version this editor cannot safely change.</p>
          <a href={`/api/v1/notebooks/pages/${pageId}/document`} download>
            Download original document
          </a>
          <a href={`/library/notes/${pageId}`}>Read saved version</a>
        </div>
      ) : (
        <>
          <input
            className="nb-title"
            aria-label="Page title"
            placeholder="Untitled"
            value={draft.document.title}
            readOnly={draft.readOnly}
            maxLength={200}
            onChange={(e) =>
              update({ ...draft.document, title: e.target.value })
            }
          />
          <details
            className="nb-formatting"
            open={formatting}
            onToggle={(e) => setFormatting(e.currentTarget.open)}
          >
            <summary>Formatting</summary>
            <NotebookToolbar editor={editor} />
          </details>
          <div className={`nb-document-layout${panel ? " has-panel" : ""}`}>
            <div className="nb-sheet">
              <NotebookEditor
                document={draft.document}
                onTransaction={(next) => update(next, true)}
                onSelectionChange={setSelection}
                onEditor={setEditor}
                readOnly={draft.readOnly}
              />
              <p className="nb-page-end">Your words, at your pace.</p>
            </div>
            {panel && (
              <aside className="nb-side-panel">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setPanel(null)}
                >
                  Close panel
                </Button>
                {panel === "annotations" ? (
                  <NotebookAnnotations
                    document={draft.document}
                    selection={selection}
                    onChange={update}
                  />
                ) : panel === "sources" ? (
                  <NotebookSources
                    workspaceId={workspaceId}
                    document={draft.document}
                    onChange={(next) =>
                      update({
                        ...draft.state.current.document,
                        sources: next.sources,
                      })
                    }
                  />
                ) : panel === "study" ? (
                  <NotebookStudy pageId={pageId} flush={draft.flush} />
                ) : (
                  <NotebookAssistance
                    pageId={pageId}
                    selection={selection}
                    flush={draft.flush}
                    onAccepted={(remote, generation) => {
                      if (draft.state.current.generation !== generation) {
                        draft.replace(remote, generation);
                        return draft.state.current.generation;
                      }
                      draft.replace(remote, generation);
                      if (editor) {
                        const tr = editor.state.tr.replaceWith(
                          0,
                          editor.state.doc.content.size,
                          editor.schema.nodeFromJSON(remote.document.content)
                            .content,
                        );
                        editor.view.dispatch(tr);
                      }
                      return draft.state.current.generation;
                    }}
                    localGeneration={draft.state.current.generation}
                  />
                )}
              </aside>
            )}
          </div>
        </>
      )}
      {anchorChange&&<Dialog title="Keep the attached margin notes?" onClose={()=>{setAnchorChange(null);editor?.commands.setContent(draft.state.current.document.content,{emitUpdate:false});}}><p>The passage you removed has margin notes. Keep them with their quoted context, or remove them with the passage.</p><Button type="button" onClick={()=>{update(anchorChange,false,"detach");setAnchorChange(null);}}>Keep as detached notes</Button><Button type="button" variant="outline" onClick={()=>{update(anchorChange,false,"remove");setAnchorChange(null);}}>Remove attached notes</Button></Dialog>}
      {history && (
        <Dialog title="Page history" onClose={() => setHistory(null)}>
          {history.map((r) => (
            <div key={r.id} className="card-actions">
              <span>
                Version {r.number} · {r.title}
              </span>
              <a
                href={`/api/v1/notebooks/pages/${pageId}/presentation?revision=${r.id}`}
                target="_blank"
                rel="noreferrer"
              >
                Read version
              </a>
              <Button
                type="button"
                variant="outline"
                onClick={() => setRestoreId(r.id)}
              >
                Restore as new version
              </Button>
            </div>
          ))}
        </Dialog>
      )}
      {restoreId && (
        <Dialog
          title="Restore this version?"
          onClose={() => setRestoreId(null)}
        >
          <p>Your current version stays in history.</p>
          <Button
            type="button"
            onClick={() =>
              void draft
                .flush()
                .then((s) => {
                  if (!s) return;
                  return restoreNotebookRevision(pageId, {
                    revision: restoreId,
                    base_draft_revision: s.draft_revision,
                    expected_note_revision: s.note_revision,
                    request_id: crypto.randomUUID(),
                  });
                })
                .then((s) => {
                  if (s) draft.replace(s);
                  setRestoreId(null);
                  setHistory(null);
                })
                .catch((e) => setNotice(e.message))
            }
          >
            Restore version
          </Button>
        </Dialog>
      )}
      {moveOpen && (
        <Dialog title="Move page" onClose={() => setMoveOpen(false)}>
          <label>
            Destination section
            <select
              value={location}
              onChange={(e) => setLocation(e.target.value)}
            >
              <option value="">Library root</option>
              {folders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.title}
                </option>
              ))}
            </select>
          </label>
          <Button
            type="button"
            onClick={() =>
              void draft
                .flush()
                .then(() => getLibrary(workspaceId))
                .then((tree) =>
                  applyLibraryOperation(
                    workspaceId,
                    {
                      type: "move",
                      node_id: pageId,
                      parent_id: location || null,
                    },
                    tree.revision,
                  ),
                )
                .then(() => {
                  setMoveOpen(false);
                  window.location.reload();
                })
                .catch((e) => setNotice(e.message))
            }
          >
            Move page
          </Button>
        </Dialog>
      )}
      {trashConfirm && (
        <Dialog
          title="Move this page to Trash?"
          onClose={() => setTrashConfirm(false)}
        >
          <p>You can restore it from Library Trash.</p>
          <Button
            type="button"
            variant="outline"
            onClick={() => setTrashConfirm(false)}
          >
            Keep page
          </Button>
          <Button
            type="button"
            onClick={() =>
              void getLibrary(workspaceId)
                .then((tree) =>
                  applyLibraryOperation(
                    workspaceId,
                    { type: "trash", node_id: pageId },
                    tree.revision,
                  ),
                )
                .then(() => navigate(`/notebooks?workspace=${workspaceId}`))
                .catch((e) => setNotice(e.message))
            }
          >
            Move to Trash
          </Button>
        </Dialog>
      )}
    </div>
  );
}
