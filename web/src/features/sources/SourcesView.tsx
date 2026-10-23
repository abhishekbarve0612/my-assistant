import { useCallback, useEffect, useId, useState, type ChangeEvent, type FormEvent } from "react";
import { ApiError, addSource, deleteSource, listSourceFolders, listSources, scanSourceFolder } from "../../api/client";
import { listSourceLocations } from "../../api/reviews";
import type { Source, SourceFolder, SourceLocation } from "../../api/contracts";
import { Link } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import "./material.css";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";

const MAX_UPLOAD = 10 * 1024 * 1024;
const ACCEPT = ".html,.htm,.md,.markdown,.txt,.pdf";
const KIND = { html: "HTML", markdown: "Markdown", text: "Text", pdf: "PDF" } as const;

/** Material the assistant reads in this workspace: files from source folders, and uploads. */
export function SourcesView({ workspaceId }: { workspaceId: string }) {
  const headingId = useId();
  const [sources, setSources] = useState<Source[] | null>(null);
  const [folders, setFolders] = useState<SourceFolder[]>([]);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const [inspecting, setInspecting] = useState<Source | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [items, owned] = await Promise.all([listSources(workspaceId), listSourceFolders().catch(() => [] as SourceFolder[])]);
      setSources(items); setFolders(owned);
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't load sources.", action: { label: "Retry", run: () => void load() } });
    }
  }, [workspaceId]);
  useEffect(() => { void load(); }, [load]);

  const upload = async (input: Parameters<typeof addSource>[1], label: string) => {
    setBusy("add"); setNotice(null); setStatus("");
    try {
      const result = await addSource(workspaceId, input);
      setStatus(result.changed ? `Added ${label}.` : `${label} was already here, unchanged.`);
      await load();
      return true;
    } catch (error) {
      setNotice({ message: error instanceof ApiError ? error.message : "Couldn't add that. Nothing else in your library changed." });
      return false;
    } finally { setBusy(null); }
  };

  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > MAX_UPLOAD) { setNotice({ message: `${file.name} is larger than the 10 MB upload limit. Split it, or add its folder as a source folder in Settings.` }); return; }
    if (!/\.(html?|md|markdown|txt|pdf)$/i.test(file.name)) { setNotice({ message: "Use an HTML, Markdown, text, or PDF file." }); return; }
    await upload({ file }, file.name);
  };

  const paste = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    if (await upload({ text, name: name.trim() || undefined }, name.trim() || "the pasted text")) { setText(""); setName(""); }
  };

  const remove = async (source: Source) => {
    setBusy(source.id); setNotice(null);
    try { await deleteSource(source.id); setSources((previous) => previous?.filter((s) => s.id !== source.id) ?? null); }
    catch (error) { setNotice({ message: error instanceof ApiError ? error.message : "Couldn't remove that source." }); }
    finally { setBusy(null); }
  };

  const scan = async (folder: SourceFolder) => {
    setBusy(folder.id);
    try { await scanSourceFolder(folder.id); setFolders((previous) => previous.map((f) => f.id === folder.id ? { ...f, status: "scanning" } : f)); }
    catch (error) { setNotice({ message: error instanceof ApiError ? error.message : "Couldn't start a scan." }); }
    finally { setBusy(null); }
  };

  const folderPath = (id: string | null) => folders.find((f) => f.id === id)?.path;

  return <section className="sources" aria-labelledby={headingId}>
    <h2 id={headingId} className="column-label">Sources</h2>
    <Notice notice={notice} />
    {sources === null && !notice && <Loading />}
    {folders.length > 0 && <ul className="folder-status">
      {folders.map((folder) => <li key={folder.id}>
        <span><code>{folder.path}</code><small>{folderSummary(folder)}</small></span>
        <Button type="button" busy={busy === folder.id} disabled={folder.status === "scanning"} onClick={() => void scan(folder)}>Scan now</Button>
      </li>)}
    </ul>}
    {sources?.length === 0 && <p className="muted">No sources yet. Open Add material to upload a file or paste text, or add a folder in <Link to="/settings">Settings</Link>.</p>}
    {!!sources?.length && <ul className="source-list">
      {sources.map((source) => <li key={source.id}>
        <Button type="button" className="source-name source-read" aria-label={`Read ${source.name}`} onClick={() => setInspecting(source)}>{source.name}</Button>
        <small>{KIND[source.kind]} · {source.folder_id ? `From ${folderPath(source.folder_id) ?? "a source folder"}` : "Uploaded"}</small>
        {!source.folder_id && <Button type="button" className="source-remove" busy={busy === source.id} disabled={busy !== null} onClick={() => void remove(source)} aria-label={`Remove ${source.name}`}>Remove</Button>}
      </li>)}
    </ul>}
    {sources !== null && <details className="source-add material-disclosure"><summary>Add material</summary>
      <div className="field">
        <label htmlFor={`${headingId}-file`}>Upload a file</label>
        <input id={`${headingId}-file`} type="file" accept={ACCEPT} disabled={busy !== null} onChange={(e) => void pick(e)} aria-describedby={`${headingId}-limits`} />
        <small id={`${headingId}-limits`}>HTML, Markdown, text, or PDF; up to 10 MB, and 100 pages for a PDF.</small>
      </div>
      <form className="correct-form" onSubmit={paste}>
        <Field label="Paste text"><textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <Field label="Name"><input value={name} maxLength={300} placeholder="Pasted text" onChange={(e) => setName(e.target.value)} /></Field>
        <div className="card-actions"><Button type="submit" variant="outline" busy={busy === "add"} disabled={!text.trim() || busy !== null}>Add text</Button></div>
      </form>
      <p className="save-status" role="status">{status}</p>
    </details>}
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
