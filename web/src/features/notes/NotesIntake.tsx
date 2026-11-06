import type { Source } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import type { useNotesFlow } from "./useNotesFlow";

export function NotesIntake({ flow, sources, sourceError, reload }: {
  flow: ReturnType<typeof useNotesFlow>; sources: Source[] | null; sourceError: string; reload: () => void;
}) {
  const d = flow.draft.value;
  const locked = flow.busy || !!d.pending || flow.conflict;
  return <form noValidate className="notes-intake" onSubmit={event => { event.preventDefault(); flow.prepare(); }}>
    <fieldset disabled={locked} className="notes-request">
      <legend className="sr-only">Article request</legend>
      <Field label="What would you like to understand?" hint="Describe a topic, ask a question, or add instructions for your material. You can leave this blank when you supply sources.">
        <textarea rows={4} maxLength={2000} placeholder="Explain database indexes, including when they make things worse…" value={d.prompt} onChange={e => flow.update({ prompt: e.target.value })} />
      </Field>
      <label className="notes-research"><input type="checkbox" checked={d.research} onChange={e => flow.update({ research: e.target.checked })} />Include web research</label>
      <p className="muted">Uses your configured search service to find and read up to three public pages. Existing spending limits apply.</p>
    </fieldset>

    <section className="notes-material" aria-labelledby="notes-material-heading">
      <h2 id="notes-material-heading">Your material</h2>
      <p className="muted">Add a transcript, article or other resource. Combine up to eight sources.</p>
      <details className="notes-add-material" open={d.text.trim() || d.url.trim() ? true : undefined}>
        <summary>Add text or a public URL</summary>
        <fieldset disabled={locked}>
          <legend className="sr-only">Add material</legend>
          <Field label="Paste learning material"><textarea rows={6} maxLength={200000} value={d.text} onChange={e => flow.update({ text: e.target.value })} /></Field>
          <Button variant="outline" disabled={!d.text.trim() || d.sourceIds.length >= 8} onClick={flow.addText}>Add pasted text</Button>
          <div className="notes-url-row"><Field label="Public article URL"><input type="url" maxLength={2000} placeholder="https://…" value={d.url} onChange={e => flow.update({ url: e.target.value })} /></Field>
            <Button variant="outline" disabled={!d.url.trim() || d.sourceIds.length >= 8} onClick={flow.addUrl}>Add URL</Button></div>
        </fieldset>
      </details>
      <Field label="Upload a file" hint="Text, VTT/SRT transcripts, Markdown, HTML, PDF or Word. Up to 10 MiB. You can also drop a file onto this control.">
        <input type="file" accept=".txt,.vtt,.srt,.md,.markdown,.html,.htm,.pdf,.docx" disabled={flow.busy || flow.conflict || !!d.pending && d.pending.kind !== "file" || d.sourceIds.length >= 8}
          onChange={e => { const file = e.target.files?.[0]; if (file) void flow.upload(file); e.target.value = ""; }} />
      </Field>
      {sourceError && <Notice notice={{ message: sourceError, action: { label: "Reload sources", run: reload } }} />}
      {sources === null && !sourceError && <Loading label="Loading your sources…" />}
      {sources !== null && <fieldset className="notes-source-list" disabled={locked}>
        <legend>{sources.length ? "Choose sources for this article" : "No sources added yet"}</legend>
        {sources.length === 0 && <p className="muted">Add material above, or start with a topic and web research.</p>}
        {sources.map(source => <label key={source.id}><input type="checkbox" aria-label={source.name} checked={d.sourceIds.includes(source.id)}
          disabled={!d.sourceIds.includes(source.id) && d.sourceIds.length >= 8}
          onChange={e => flow.update({ sourceIds: e.target.checked ? [...d.sourceIds, source.id] : d.sourceIds.filter(id => id !== source.id) })} />
          <span>{source.name}<small className="muted">{source.kind}</small></span></label>)}
        {d.sourceIds.some(id => !sources.some(source => source.id === id)) && <p role="status">A selected source is no longer available. Remove unavailable selections before continuing.
          <Button onClick={() => flow.update({ sourceIds: d.sourceIds.filter(id => sources.some(source => source.id === id)) })}>Remove unavailable sources</Button></p>}
      </fieldset>}
    </section>
    <div className="notes-intake-footer"><p className="muted">First we inspect the material and suggest an approach. Any clarification questions are optional.</p>
      <Button type="submit" variant="primary" busy={flow.busy} disabled={locked || !d.sourceIds.length && !(d.prompt.trim() && d.research)}>Review approach</Button></div>
  </form>;
}
