import { useCallback, useEffect, useId, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { ApiError, addSource, deleteSource, listSourceFolders, listSources, newRequestId, scanSourceFolder } from "../../api/client";
import { listSourceLocations } from "../../api/reviews";
import type { Source, SourceFolder, SourceLocation } from "../../api/contracts";
import { useStoredDraft } from "../../drafts";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { MakeRecall } from "../recall/MakeRecall";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import "./material.css";
import { PublicUrlForm } from "./PublicUrlForm";
import { useRevealedFormFocus } from "../../ui/useRevealedFormFocus";

const MAX_UPLOAD = 10 * 1024 * 1024;
const ACCEPT = ".html,.htm,.md,.markdown,.txt,.pdf";
const KIND = { html: "HTML", markdown: "Markdown", text: "Text", pdf: "PDF" } as const;
interface MaterialDraft { text: string; name: string; requestId: string }
const validDraft = (value: unknown): value is MaterialDraft => !!value && typeof value === "object" && "text" in value && typeof value.text === "string"
  && "name" in value && typeof value.name === "string" && "requestId" in value && typeof value.requestId === "string" && !!value.requestId;

/** Material stays scoped to this workspace; saved mutations and list refreshes recover independently. */
export type SourceCollectionState = "loading" | "empty" | "ready" | "error";
export function SourcesView({ workspaceId, revealRequest = 0, onCollectionState }: {
  workspaceId: string;
  revealRequest?: number;
  onCollectionState?: (state: SourceCollectionState) => void;
}) {
  const headingId = useId();
  const [sources, setSources] = useState<Source[] | null>(null);
  const [folders, setFolders] = useState<SourceFolder[]>([]);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [sourceNotice, setSourceNotice] = useState<NoticeState | null>(null);
  const [folderNotice, setFolderNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [refreshing, setRefreshing] = useState(true);
  const [foldersLoading, setFoldersLoading] = useState(true);
  const initial = useRef<MaterialDraft>({ text: "", name: "", requestId: newRequestId() });
  const draft = useStoredDraft(`source-paste:${workspaceId}`, initial.current, validDraft);
  const [addOpen, setAddOpen] = useState(draft.recovered && !!(draft.value.text || draft.value.name));
  const revealed = useRevealedFormFocus<HTMLDetailsElement>(addOpen, revealRequest);
  useEffect(() => { if (revealRequest > 0) setAddOpen(true); }, [revealRequest]);
  const draftRef = useRef(draft); draftRef.current = draft;
  const [inspecting, setInspecting] = useState<Source | null>(null);
  const [removing, setRemoving] = useState<{ source: Source; requestId: string } | null>(null);
  const [removeNotice, setRemoveNotice] = useState<NoticeState | null>(null);
  const [pendingFile, setPendingFile] = useState<{ file: File; requestId: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [focusRemoved, setFocusRemoved] = useState(false);
  const reader = useRef<AbortController | null>(null);
  const folderReader = useRef<AbortController | null>(null);
  const writer = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const summary = useRef<HTMLElement>(null);
  const formElement = useRef<HTMLFormElement>(null);
  useEffect(() => {
    onCollectionState?.(sourceNotice ? "error" : refreshing || sources === null ? "loading" : sources.length ? "ready" : "empty");
  }, [sources, sourceNotice, refreshing, onCollectionState]);

  const refreshSources = useCallback(async (afterSave = false) => {
    reader.current?.abort(); const controller = new AbortController(); reader.current = controller;
    setSourceNotice(null); setRefreshing(true);
    try { const items = await listSources(workspaceId, controller.signal); if (!controller.signal.aborted) setSources(items); }
    catch (error) {
      if (!controller.signal.aborted) setSourceNotice({ message: afterSave ? "Material was saved, but the source list could not be refreshed. Refresh sources to see it; do not upload it again."
        : error instanceof ApiError ? error.message : "Couldn't load sources.", action: { label: "Retry source list", run: () => void refreshSources() } });
    } finally { if (!controller.signal.aborted) setRefreshing(false); }
  }, [workspaceId]);
  const refreshFolders = useCallback(async () => {
    folderReader.current?.abort(); const controller = new AbortController(); folderReader.current = controller;
    setFolderNotice(null); setFoldersLoading(true);
    try { const found = await listSourceFolders(controller.signal); if (!controller.signal.aborted) setFolders(found); }
    catch {
      if (!controller.signal.aborted) setFolderNotice({ message: "Sources are available, but folder status could not be loaded. Uploads and pasted text still work.", action: { label: "Retry folder status", run: () => void refreshFolders() } });
    } finally { if (!controller.signal.aborted) setFoldersLoading(false); }
  }, []);
  useEffect(() => {
    void refreshSources(); void refreshFolders();
    return () => { reader.current?.abort(); folderReader.current?.abort(); writer.current?.abort(); };
  }, [refreshSources, refreshFolders]);
  useEffect(() => { if (focusRemoved) { heading.current?.focus(); setFocusRemoved(false); } }, [focusRemoved]);
  const locked = busy !== null;
  const edit = (patch: Partial<Pick<MaterialDraft, "text" | "name">>) => {
    if (writer.current) return;
    const next = { ...draft.value, ...patch, requestId: newRequestId() };
    setNotice(null); setStatus("");
    if (!next.text && !next.name) draft.clear(); else draft.setValue(next);
  };
  const upload = async (input: Parameters<typeof addSource>[1], label: string, requestId: string) => {
    if (writer.current) return false;
    const controller = new AbortController(); writer.current = controller;
    setBusy("add"); setNotice(null); setStatus("");
    try {
      const result = await addSource(workspaceId, input, requestId, controller.signal);
      if (controller.signal.aborted) return false;
      setStatus(result.changed ? `Added ${label}.` : `${label} was already here, unchanged.`);
      await refreshSources(true);
      return !controller.signal.aborted;
    } catch (error) {
      if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't confirm that material was saved. Your input is kept; retry explicitly." });
      return false;
    } finally { writer.current = null; if (!controller.signal.aborted) setBusy(null); }
  };
  const sendFile = async (selection: { file: File; requestId: string }) => {
    if (await upload({ file: selection.file }, selection.file.name, selection.requestId)) setPendingFile(null);
  };
  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]; event.target.value = "";
    if (!file || writer.current) return;
    if (file.size > MAX_UPLOAD) { setNotice({ message: `${file.name} is larger than the 10 MB upload limit. Split it, or add its folder as a source folder in Settings.` }); return; }
    if (!/\.(html?|md|markdown|txt|pdf)$/i.test(file.name)) { setNotice({ message: "Use an HTML, Markdown, text, or PDF file." }); return; }
    const selected = { file, requestId: newRequestId() }; setPendingFile(selected);
    await sendFile(selected);
  };
  const paste = async (event: FormEvent) => {
    event.preventDefault();
    const saved = draft.value;
    if (!saved.text.trim() || writer.current) return;
    if (new TextEncoder().encode(saved.text).byteLength > MAX_UPLOAD) { setNotice({ message: "Pasted text exceeds 10 MB. Split it into smaller sources." }); formElement.current?.querySelector("textarea")?.focus(); return; }
    if (await upload({ text: saved.text, name: saved.name.trim() || undefined }, saved.name.trim() || "the pasted text", saved.requestId)) draftRef.current.clear();
  };
  const remove = async () => {
    if (!removing || writer.current || refreshing) return;
    const { source, requestId } = removing;
    const controller = new AbortController(); writer.current = controller;
    setBusy(source.id); setRemoveNotice(null); setStatus("");
    try {
      await deleteSource(source.id, requestId, controller.signal);
      if (controller.signal.aborted) return;
      setSources((previous) => previous?.filter((s) => s.id !== source.id) ?? null);
      setRemoving(null); setStatus(`Removed ${source.name} from active sources.`); setFocusRemoved(true);
    } catch (error) { if (!controller.signal.aborted) setRemoveNotice({ message: error instanceof ApiError ? error.message : "Couldn't confirm removal. Retry to check the same request." }); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(null); }
  };
  const scan = async (folder: SourceFolder) => {
    if (writer.current) return;
    const controller = new AbortController(); writer.current = controller;
    setBusy(folder.id); setNotice(null); setStatus("");
    try {
      await scanSourceFolder(folder.id);
      if (controller.signal.aborted) return;
      setFolders((previous) => previous.map((f) => f.id === folder.id ? { ...f, status: "scanning" } : f));
      setStatus(`Scan started for ${folder.path}. Refresh sources to check its progress.`);
    } catch (error) { if (!controller.signal.aborted) setNotice({ message: error instanceof ApiError ? error.message : "Couldn't start a scan." }); }
    finally { writer.current = null; if (!controller.signal.aborted) setBusy(null); }
  };
  const folderPath = (id: string | null) => folders.find((f) => f.id === id)?.path;

  return <section className="sources" aria-labelledby={headingId}>
    <div className="sources-header"><h2 id={headingId} ref={heading} tabIndex={-1} className="column-label">Sources</h2>
      {sources !== null && <Button variant="outline" busy={refreshing || foldersLoading} disabled={locked} onClick={() => { void refreshSources(); void refreshFolders(); }}>Refresh sources</Button>}
    </div>
    <Notice notice={notice} /><Notice notice={sourceNotice} />
    {sources !== null && <Notice notice={folderNotice} />}
    {sources === null && !sourceNotice && <Loading label="Loading sources…" />}
    <p className="save-status" role="status">{status}</p>
    {folders.length > 0 && <ul className="folder-status">{folders.map((folder) => <li key={folder.id}>
      <span><code>{folder.path}</code><small>{folderSummary(folder)}</small></span>
      <Button type="button" busy={busy === folder.id} disabled={locked || refreshing || foldersLoading || folder.status === "scanning"} onClick={() => void scan(folder)}>Scan now</Button>
    </li>)}</ul>}
    {sources?.length === 0 && <p className="muted">No sources yet. Open Add material to upload a file or paste text, or add a folder in <Link to="/settings#settings-source-folders">Settings</Link>.</p>}
    {!!sources?.length && <ul className="source-list">{sources.map((source) => <li key={source.id}>
      <Button type="button" className="source-name source-read" aria-label={`Read ${source.name}`} onClick={() => setInspecting(source)}>{source.name}</Button>
      <small>{KIND[source.kind]} · {source.folder_id ? `From ${folderPath(source.folder_id) ?? "a source folder"}` : "Uploaded"}</small>
      <MakeRecall workspaceId={workspaceId} kind="source" id={source.id} name={source.name} />
      {!source.folder_id && <Button type="button" className="source-remove" busy={busy === source.id} disabled={locked || refreshing} onClick={() => { setRemoveNotice(null); setRemoving({ source, requestId: newRequestId() }); }} aria-label={`Remove ${source.name}`}>Remove</Button>}
    </li>)}</ul>}
    {sources !== null && <details ref={revealed.contentRef} className="source-add material-disclosure" open={addOpen} onToggle={event => setAddOpen(event.currentTarget.open)}><summary ref={summary}>Add material</summary>
      <PublicUrlForm workspaceId={workspaceId} onSaved={() => void refreshSources(true)} />
      <div className="field"><label htmlFor={`${headingId}-file`}>Upload a file</label>
        <input id={`${headingId}-file`} type="file" accept={ACCEPT} disabled={locked || !!pendingFile} onChange={(e) => void pick(e)} aria-describedby={`${headingId}-limits`} />
        <small id={`${headingId}-limits`}>HTML, Markdown, text, or PDF; up to 10 MB, and 100 pages for a PDF.</small>
      </div>
      {pendingFile && !locked && <div className="callout"><p>{pendingFile.file.name} is kept on this page for an explicit retry.</p><div className="form-actions"><Button variant="outline" onClick={() => void sendFile(pendingFile)}>Retry file upload</Button><Button onClick={() => { setPendingFile(null); setNotice(null); }}>Discard selected file</Button></div></div>}
      <form className="correct-form" noValidate ref={formElement} onSubmit={(event) => void paste(event)}>
        <fieldset className="material-paste-fields" disabled={locked}>
          <legend className="sr-only">Pasted source</legend>
          <Field label="Paste text"><textarea rows={3} value={draft.value.text} onChange={(e) => edit({ text: e.target.value })} /></Field>
          <Field label="Name"><input value={draft.value.name} maxLength={300} placeholder="Pasted text" onChange={(e) => edit({ name: e.target.value })} /></Field>
          <p className="muted">{draft.status === "unavailable" ? "Local recovery is unavailable. Keep this page open until your material is saved." : draft.recovered && (draft.value.text || draft.value.name) ? "Recovered your unfinished material." : draft.status === "saved" ? "Pasted draft saved on this device." : "Pasted drafts are saved on this device; selected files stay on this page."}</p>
          <div className="card-actions"><Button type="submit" variant="outline" busy={busy === "add"} disabled={!draft.value.text.trim()}>Add text</Button>
            {(draft.value.text || draft.value.name) && <Button onClick={() => { draft.clear(); setNotice(null); setStatus(""); }}>Discard pasted draft</Button>}
          </div>
        </fieldset>
      </form>
    </details>}
    {removing && <Dialog title={`Remove ${removing.source.name}?`} busy={locked} onClose={() => { if (!locked) setRemoving(null); }}>
      <p>The assistant will stop finding this source in new searches. Existing citations keep their stored versions.</p>
      <Notice notice={removeNotice} />
      <div className="form-actions"><Button variant="outline" disabled={locked} onClick={() => setRemoving(null)}>Cancel</Button><Button variant="primary" className="danger" busy={locked} onClick={() => void remove()}>Remove source</Button></div>
    </Dialog>}
    {inspecting && <SourceReader source={inspecting} onClose={() => setInspecting(null)} />}
  </section>;
}

function folderSummary(folder: SourceFolder): string {
  const kind = folder.kind === "web_notes" ? "Web Notes library" : "Folder";
  if (folder.status === "scanning") return `${kind} · Scanning…`;
  if (folder.status === "unavailable") return `${kind} · Can't be read right now`;
  const report = folder.last_report;
  if (!report) return `${kind} · Waiting for its first scan`;
  return `${kind} · Last scan: ${report.added} added, ${report.changed} changed, ${report.removed} removed${report.skipped.length ? `, ${report.skipped.length} skipped` : ""}`;
}


function SourceReader({ source, onClose }: { source: Source; onClose: () => void }) {
  const [locations, setLocations] = useState<SourceLocation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setLocations(null); setError(null);
    void listSourceLocations(source.id, source.revision).then((items) => { if (active) setLocations(items); }).catch((failure) => {
      if (active) setError(failure instanceof ApiError ? failure.message : "Couldn't open this source. Your other material still works.");
    });
    return () => { active = false; };
  }, [source.id, source.revision, attempt]);
  return <Dialog className="material-reader-dialog" title={source.name} onClose={onClose}>
    <p className="muted">Extracted reading text · {KIND[source.kind]}</p>
    {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => setAttempt((n) => n + 1) } }} />}
    {!error && !locations && <Loading label="Opening source…" />}
    {locations?.length === 0 && <p className="muted">No readable text was stored for this source.</p>}
    {locations?.map((location) => <section key={location.location_id} className="material-section">
      <h3>{location.heading || (location.page ? `Page ${location.page}` : source.name)}</h3>
      {!location.current && <p className="muted">A retained version; this source has changed or is no longer active.</p>}
      <p className="material-text">{location.text}</p>
    </section>)}
  </Dialog>;
}
