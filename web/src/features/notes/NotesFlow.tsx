import { useCallback, useEffect, useState } from "react";
import { listSources } from "../../api/client";
import type { Job, Source } from "../../api/contracts";
import type { NotesResearch } from "../../api/notesWorkspace";
import { Button } from "../../ui/Button";
import { ChoiceCards, Field } from "../../ui/Form";
import { Loading, Notice } from "../../ui/Notice";
import { Link, paths } from "../../router";
import { NotesIntake } from "./NotesIntake";
import { running, useNotesFlow } from "./useNotesFlow";
import "./notes.css";

const terminal = (job: Job | null) => !!job && ["succeeded", "failed", "cancelled"].includes(job.state);

function ResearchImports({ report }: { report: NotesResearch | undefined }) {
  if (!report || !report.saved.length && !report.failed.length) return null;
  return <section className="notes-research-report" aria-label="Research material">
    <h3>Research material</h3>
    {report.saved.length > 0 && <><p>These pages were saved as sources, including if this preparation stopped later.</p><ul>
      {report.saved.map((page, index) => <li key={`${page.source_id}-${index}`}><a href={page.url} target="_blank" rel="noreferrer">{page.name}</a></li>)}
    </ul></>}
    {report.failed.map(page => <p key={page.url}>Could not read {page.url}: {page.message}</p>)}
  </section>;
}

function SetAside({ flow, target }: { flow: ReturnType<typeof useNotesFlow>; target: "preparation" | "generation" }) {
  return <details className="notes-set-aside"><summary>Set this request aside</summary>
    <p>The provider may have charged for this request. Setting it aside keeps its saved status;
      it does not cancel the provider's work, settle its cost, or retry it.</p>
    <Button variant="outline" disabled={flow.busy || !!flow.draft.value.pending || flow.conflict} onClick={() => flow.setAside(target)}>
      {target === "preparation" ? "Keep request and return to material" : "Keep request and return to approach"}
    </Button>
  </details>;
}

export function NotesFlow({ workspaceId }: { workspaceId: string }) {
  const [sources, setSources] = useState<Source[] | null>(null);
  const [sourceError, setSourceError] = useState("");
  const [sourceTick, setSourceTick] = useState(0);
  const reload = useCallback(() => setSourceTick(t => t + 1), []);
  useEffect(() => {
    const controller = new AbortController(); setSourceError("");
    listSources(workspaceId, controller.signal).then(
      result => { if (!controller.signal.aborted) setSources(result); },
      error => { if (!controller.signal.aborted) setSourceError(error instanceof Error ? error.message : "Couldn't load sources."); },
    );
    return () => controller.abort();
  }, [workspaceId, sourceTick]);
  const flow = useNotesFlow(workspaceId, reload);
  const { draft, preparation, generation, brief } = flow;
  const d = draft.value;
  const locked = flow.busy || !!d.pending || flow.conflict;
  const articleId = generation?.state === "succeeded" && typeof generation.result?.note_id === "string" ? generation.result.note_id : null;
  const importPending = d.pending && ["text", "url", "file"].includes(d.pending.kind);
  return <div className="notes-flow">
    <ol className="notes-progress" aria-label="Article progress">
      <li aria-current={!d.preparationId ? "step" : undefined}>Add material</li>
      <li aria-current={d.preparationId && !d.generationId ? "step" : undefined}>Review approach</li>
      <li aria-current={d.generationId ? "step" : undefined}>Read your article</li>
    </ol>
    <Notice notice={flow.error ? { message: flow.error } : null} />
    <Notice tone="info" notice={flow.notice ? { message: flow.notice } : null} />
    {draft.status === "unavailable" && <p role="status">Browser recovery is unavailable. Keep this page open until your work is confirmed.</p>}
    {flow.conflict && <Button onClick={flow.reloadSaved}>Reload saved request</Button>}
    {d.pending && !flow.busy && !flow.conflict && <div className="notes-recovery"><p role="status">The last request is unconfirmed. Check its original result before starting another.</p>
      <Button variant="outline" onClick={flow.reconcile}>{importPending ? "Check import result" : "Check original request"}</Button>
      {flow.importMissing && ["text", "url"].includes(d.pending.kind) && <Button onClick={flow.retryImport}>Retry original import</Button>}
      {d.pending.kind === "file" && <p className="muted">Pending file: {d.pending.name}. If it has not arrived, select the same file below to retry with its original identity.</p>}
    </div>}

    {!d.preparationId && <NotesIntake flow={flow} sources={sources} sourceError={sourceError} reload={reload} />}
    {d.preparationId && !preparation && <Loading label="Opening your preparation…" />}
    {preparation && !brief && <section className="notes-job" aria-label="Article preparation">
      {running(preparation) ? <Loading label="Inspecting your material and preparing an approach…" />
        : <h2>{preparation.state === "cancelled" ? "Preparation cancelled" : "Preparation needs attention"}</h2>}
      {preparation.error?.message && <Notice notice={{ message: preparation.error.message }} />}
      <ResearchImports report={preparation.result?.research as NotesResearch | undefined} />
      {preparation.state === "needs_reconciliation" && <p>The request may have reached the provider. Check usage and progress before starting another paid request.</p>}
      {preparation.state === "needs_reconciliation" && <SetAside flow={flow} target="preparation" />}
      <div className="form-actions"><Button onClick={flow.refresh}>Refresh status</Button>
        {running(preparation) && <Button disabled={locked} onClick={() => flow.cancel("preparation")}>Cancel preparation</Button>}
        {terminal(preparation) && <Button disabled={locked} onClick={flow.back}>Back to material</Button>}</div>
    </section>}

    {brief && !d.generationId && <section className="notes-review" aria-labelledby="notes-review-heading">
      <header><h2 id="notes-review-heading">Review your article</h2><h3>{brief.brief.title}</h3><p>{brief.brief.summary}</p></header>
      {brief.made_by === "fallback" && <Notice tone="info" notice={{ message: "Demo preparation: this is a basic source outline. Configure a live model for tailored approaches, questions and explanations." }} />}
      <details className="notes-source-report"><summary>Sources and inspection coverage</summary>
        <p>Inspected {brief.inspected_characters.toLocaleString()} of {brief.available_characters.toLocaleString()} available characters for this preparation. Generation uses the selected sources through the notes engine.</p>
        {brief.unread_chunks > 0 && <p>{brief.unread_chunks} additional source chunks are outside the reading limit.</p>}
        <ul>{brief.sources.map(source => <li key={source.id}>{source.title}</li>)}</ul>
        <ResearchImports report={brief.research} />
      </details>
      {brief.brief.gaps.length > 0 && <section className="notes-gaps"><h3>Source gaps to keep in mind</h3><ul>{brief.brief.gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul></section>}
      <form noValidate onSubmit={e => { e.preventDefault(); flow.generate(); }}>
        <fieldset disabled={locked || !!d.generationId} className="notes-editorial">
          <legend className="sr-only">Article approach</legend>
          <ChoiceCards legend="How to explain it" name={`approach-${workspaceId}`} value={d.approachId || brief.brief.recommended_approach}
            onChange={approachId => flow.update({ approachId })} options={brief.brief.approaches.map(a => ({ id: a.id,
              label: a.label + (a.id === brief.brief.recommended_approach ? " (Recommended)" : ""), description: a.reason }))} />
          <section className="notes-outline"><h3>Proposed outline</h3><ol>{(brief.brief.approaches.find(a => a.id === (d.approachId || brief.brief.recommended_approach))?.outline ?? []).map((heading, i) => <li key={i}>{heading}</li>)}</ol></section>
          {brief.brief.prerequisites.length > 0 && <p><strong>Background to cover:</strong> {brief.brief.prerequisites.join(", ")}</p>}
          {brief.brief.questions.length > 0 && <section className="notes-questions"><h3>A few optional clarifications</h3><p className="muted">Leave these blank to use the recommended defaults.</p>
            {brief.brief.questions.map(q => <div key={q.id}><Field label={q.question} hint={`${q.reason} Recommended: ${q.recommendation}`}>
              <textarea rows={2} maxLength={1000} placeholder={q.recommendation} value={d.answers[q.id] ?? ""} onChange={e => flow.update({ answers: { ...d.answers, [q.id]: e.target.value } })} />
            </Field>{q.options.length > 0 && <div className="notes-answer-options">{q.options.map(option => <Button key={option} variant="outline" aria-pressed={d.answers[q.id] === option} onClick={() => flow.update({ answers: { ...d.answers, [q.id]: option } })}>{option}</Button>)}</div>}</div>)}
          </section>}
          <Field label="Additional instructions"><textarea rows={3} maxLength={2000} value={d.instructions} onChange={e => flow.update({ instructions: e.target.value })} /></Field>
          <Field label="Article depth"><select value={d.length} onChange={e => flow.update({ length: e.target.value as typeof d.length })}>
            <option value="short">Essential explanation</option><option value="standard">Balanced explanation</option><option value="deep">Detailed explanation</option>
          </select></Field>
          <p className="muted">The article will be saved in your Library. Generation uses your configured models and spending limits.</p>
          <div className="form-actions"><Button type="submit" variant="primary" busy={flow.busy}>Generate article</Button><Button onClick={flow.back}>Back to material</Button></div>
        </fieldset>
      </form>
    </section>}

    {generation && <section className="notes-job" aria-label="Article generation">
      {running(generation) ? <Loading label="Writing your article…" /> : <h2>{articleId ? "Your article is ready" : generation.state === "cancelled" ? "Generation cancelled" : "Generation needs attention"}</h2>}
      {generation.error?.message && <Notice notice={{ message: generation.error.message }} />}
      {generation.state === "needs_reconciliation" && <p>The provider result is unconfirmed. Refresh status and check usage before requesting another article.</p>}
      {generation.state === "needs_reconciliation" && <SetAside flow={flow} target="generation" />}
      {generation.state === "succeeded" && !articleId && <p>The job finished without saving an article. Check your model configuration before starting again.</p>}
      {generation.result?.made_by === "extractive" && <p>This demo article uses sentences from your sources. A live model is needed for rewritten explanations.</p>}
      <div className="form-actions">{articleId && <Link className="button button-primary" to={paths.note(articleId)}>Open article</Link>}
        <Button onClick={flow.refresh}>Refresh status</Button>
        {running(generation) && <Button disabled={locked} onClick={() => flow.cancel("generation")}>Cancel generation</Button>}
        {terminal(generation) && !articleId && <Button disabled={locked} onClick={flow.returnToApproach}>Return to approach</Button>}
        {terminal(generation) && <Button disabled={locked} onClick={flow.reset}>Start another article</Button>}
      </div>
    </section>}
    {(d.history?.length ?? 0) > 0 && <details className="notes-earlier-requests"><summary>Earlier requests</summary>
      <p className="muted">Requests you explicitly set aside. Refreshing their status starts no new generation.</p>
      <ul>{d.history!.map(item => <li key={item.id}>
        <strong>{item.kind === "preparation" ? "Article preparation" : "Article generation"}</strong>
        <p>{item.state === "needs_reconciliation" ? "Provider result unconfirmed" : item.state.replaceAll("_", " ")}</p>
        <ResearchImports report={item.research} />
        <Button disabled={locked} onClick={() => flow.refreshEarlier(item.id)}>Refresh saved status</Button>
        {item.noteId && <Link className="button button-outline" to={paths.note(item.noteId)}>Open saved article</Link>}
      </li>)}</ul>
    </details>}
  </div>;
}
