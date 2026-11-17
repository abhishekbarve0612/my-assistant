import { useEffect, useState } from "react";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { Link, navigate, useSearch } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { CompanionFace } from "../../ui/CompanionFace";
import { useAppearance } from "../../theme/appearance";
import { RoomHeading } from "../../ui/RoomHeading";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import {
  listNotebooks,
  registerNotebook,
  previewNotebookConversion,
  convertNotebook,
  type NotebookIndex,
  type NotebookEntry,
} from "../../api/notebooks";
import { NotebookPage } from "./NotebookPage";
import { blockId } from "./document";
import { MaterialSearch } from "../sources/MaterialSearch";
import { getNote, applyLibraryOperation } from "../../api/client";
import "./notebooks.css";
import { useConversationLayout } from "../workspaces/ConversationLayout";
export function NotebookView({
  data,
  pageId,
}: {
  data: ShellData;
  pageId: string | null;
}) {
  const layout = useConversationLayout();
  const { style } = useAppearance();
  const search = useSearch(),
    params = new URLSearchParams(search);
  const wid =
    data.workspaces?.find((w) => w.id === params.get("workspace"))?.id ??
    data.workspaces?.[0]?.id;
  const [index, setIndex] = useState<NotebookIndex | null>(null),
    [error, setError] = useState<string | null>(null),
    [query, setQuery] = useState(""),
    [browse, setBrowse] = useState(false),
    [creating, setCreating] = useState(false),
    [title, setTitle] = useState(""),
    [sectionName, setSectionName] = useState(""),
    [conversion, setConversion] = useState<{
      noteId: string;
      revision: string;
      warnings: string[];
    } | null>(null),
    [chosenParent, setChosenParent] = useState<string | null>(
      params.get("parent"),
    );
  const load = async () => {
    if (!wid) return;
    try {
      setIndex(await listNotebooks(wid));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not open notebooks.");
    }
  };
  useEffect(() => {
    setIndex(null);
    void load();
  }, [wid]);
  const open = (id: string, parent?: string | null) => {
    setChosenParent(parent ?? null);
    navigate(
      `/notebooks/pages/${id}?workspace=${encodeURIComponent(wid ?? "")}${parent ? `&parent=${encodeURIComponent(parent)}` : ""}`,
    );
  };
  const preview = async (id: string) => {
    try {
      const n = await getNote(id);
      const p = await previewNotebookConversion(id, n.revision);
      setConversion({ noteId: id, revision: n.revision, warnings: p.warnings });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const entries = (nodes: NotebookEntry[], depth = 0): React.ReactNode =>
    nodes
      .filter(
        (n) =>
          !query ||
          n.kind === "folder" ||
          n.title.toLowerCase().includes(query.toLowerCase()),
      )
      .map((n) => (
        <div key={n.id} style={{ paddingLeft: depth ? 12 : 0 }}>
          {n.kind === "folder" ? (
            <details open>
              <summary onClick={() => setChosenParent(n.id)}>{n.title}</summary>
              {entries(n.children ?? [], depth + 1)}
              <Button
                type="button"
                variant="outline"
                onClick={() => open(blockId(), n.id)}
              >
                New page here
              </Button>
            </details>
          ) : n.representation === "notebook" ? (
            <button
              type="button"
              className={`nb-page-link${pageId === n.id ? " active" : ""}`}
              onClick={() =>
                open(n.id, n.kind === "my_note" ? chosenParent : null)
              }
            >
              {n.title}
            </button>
          ) : (
            <Link className="nb-page-link" to={`/library/notes/${n.id}`}>
              {n.title}
              <small>
                {n.kind === "study_guide" ? "Study guide" : "Library note"}
              </small>
            </Link>
          )}
          {n.kind === "my_note" && n.representation !== "notebook" && (
            <Button
              type="button"
              variant="outline"
              onClick={() => void preview(n.id)}
            >
              Copy to Notebook
            </Button>
          )}
        </div>
      ));
  return (
    <section
      className={`page nb-workspace${(layout.focused ? " nb-focused" : "") + (browse ? " nb-nav-open" : "") + (pageId ? " nb-has-page" : "")}`}
    >
      <RoomHeading room="notes" title="Notebook" description="A place to make sense of what you learn.">
        <div className="card-actions">
          <Button
            type="button"
            className="nb-mobile-browse"
            variant="outline"
            aria-expanded={browse}
            onClick={() => setBrowse(!browse)}
          >
            Browse pages
          </Button>
          <Field label="Subject">
            <select
              value={wid ?? ""}
              onChange={(e) =>
                navigate(
                  `/notebooks?workspace=${encodeURIComponent(e.target.value)}`,
                )
              }
            >
              {data.workspaces?.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.title}
                </option>
              ))}
            </select>
          </Field>
          <details className="nb-management"><summary>Notebook options</summary>
          <Button
            type="button"
            variant="outline"
            onClick={() => setCreating(true)}
          >
            New notebook
          </Button></details>
          <Button
            type="button"
            disabled={!wid}
            variant="primary"
            onClick={() => open(blockId(), chosenParent)}
          >
            New page
          </Button>
        </div>
      </RoomHeading>
      <nav className="room-entry-links" aria-label="Notebook tools"><Link to={`/notes${wid ? `?workspace=${encodeURIComponent(wid)}` : ""}`}>Make notes from material</Link><Link to={`/library${wid ? `?workspace=${encodeURIComponent(wid)}` : ""}`}>Saved reading</Link></nav>
      {error && (
        <Notice
          notice={{
            message: error,
            action: { label: "Retry", run: () => void load() },
          }}
        />
      )}
      {!wid ? (
        <p>Create a subject to start keeping study notes.</p>
      ) : (
        <div className="nb-workbench">
          <nav className="nb-navigation" aria-label="Notebook pages">
            <Field label="Find a page">
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search titles"
              />
            </Field>
            {query && (
              <Button
                type="button"
                variant="outline"
                onClick={() => setQuery("")}
              >
                Clear search
              </Button>
            )}
            {index ? (
              entries(index.entries)
            ) : (
              <p role="status">Opening notebooks…</p>
            )}
            {index?.drafts.length ? (
              <details>
                <summary>Recoverable drafts</summary>
                {index.drafts.map((d, i) => (
                  <button
                    type="button"
                    className="nb-page-link"
                    key={d.page_id}
                    onClick={() => open(d.page_id)}
                  >
                    Recovered draft {i + 1}
                  </button>
                ))}
              </details>
            ) : null}
            <details>
              <summary>Search note contents</summary>
              {wid && <MaterialSearch workspaceId={wid} />}
            </details>
            <Link to="/library">Saved reading</Link>
            {chosenParent && (
              <form
                noValidate
                onSubmit={(e) => {
                  e.preventDefault();
                  if (wid && index && sectionName.trim())
                    void applyLibraryOperation(
                      wid,
                      {
                        type: "create_folder",
                        parent_id: chosenParent,
                        title: sectionName,
                      },
                      index.library_revision,
                    )
                      .then(() => {
                        setSectionName("");
                        void load();
                      })
                      .catch((e) => setError(e.message));
                }}
              >
                <label>
                  New section
                  <input
                    value={sectionName}
                    onChange={(e) => setSectionName(e.target.value)}
                  />
                </label>
                <Button type="submit" disabled={!sectionName.trim()}>
                  Create section
                </Button>
              </form>
            )}
          </nav>
          {pageId && index ? (
            <NotebookPage
              key={`${wid}:${pageId}`}
              ownerId={index?.owner_id ?? "loading"}
              workspaceId={wid}
              pageId={pageId}
              parentId={chosenParent}
              onCommitted={() => void load()}
            />
          ) : (
            <div className="nb-empty">
              <span className="nb-paper-icon" aria-hidden="true">
                {style === "companion" ? <CompanionFace size={64} /> : "Aa"}
              </span>
              <h2>A place to make sense of what you learn.</h2>
              <p>
                Keep a definition, try an example, or write the question you
                want to come back to.
              </p>
              <Button
                type="button"
                onClick={() => open(blockId(), chosenParent)}
              >
                Start a page
              </Button>
              <small>No template needed. Rough notes are welcome.</small>
            </div>
          )}
        </div>
      )}
      {conversion && wid && (
        <Dialog title="Copy into Notebook" onClose={() => setConversion(null)}>
          <p>
            The original note and its history stay intact. This creates an
            editable copy.
          </p>
          {conversion.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
          <Button
            type="button"
            onClick={() => {
              const id = blockId();
              void convertNotebook(wid, {
                note_id: conversion.noteId,
                revision: conversion.revision,
                page_id: id,
                parent_id: chosenParent,
                expected_tree_revision: null,
                request_id: crypto.randomUUID(),
              })
                .then(() => {
                  setConversion(null);
                  open(id, chosenParent);
                  void load();
                })
                .catch((e) => setError(e.message));
            }}
          >
            Create notebook copy
          </Button>
        </Dialog>
      )}
      {creating && wid && (
        <Dialog title="New notebook" onClose={() => setCreating(false)}>
          <form
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void registerNotebook(wid, {
                title: title.trim(),
                root_id: null,
                expected_tree_revision: index?.library_revision ?? null,
                request_id: crypto.randomUUID(),
              })
                .then((r) => {
                  setChosenParent(r.root_id);
                  setCreating(false);
                  setTitle("");
                  void load();
                })
                .catch((e) => setError(e.message));
            }}
          >
            <label>
              Notebook name
              <input
                autoFocus
                value={title}
                maxLength={200}
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
            <Button type="submit" disabled={!title.trim()}>
              Create notebook
            </Button>
          </form>
        </Dialog>
      )}
    </section>
  );
}
