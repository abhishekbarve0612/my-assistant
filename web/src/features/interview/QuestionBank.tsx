import { useCallback, useEffect, useState, type FormEvent } from "react";
import { addQuestion, ApiError, decideQuestions, getJob, importQuestions, listQuestions, listSources, newRequestId } from "../../api/client";
import type { ImportReport, InterviewLevel, InterviewQuestion, QuestionDecision, QuestionKind, Source } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { useRevealedFormFocus } from "../../ui/useRevealedFormFocus";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import { KIND_TITLES, KINDS } from "./kinds";

const KIND_LABEL = (kind: QuestionKind) => (kind === "unsorted" ? "Unsorted" : KIND_TITLES[kind]);
type Filter = InterviewQuestion["state"];

/** The question bank: imports from the owner's files, review of what came in, and manual adds. */
export function QuestionBank({ data }: { data: ShellData }) {
  const [questions, setQuestions] = useState<InterviewQuestion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("pending");

  const load = useCallback(async () => {
    setError(null);
    try { setQuestions(await listQuestions()); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't load the question bank."); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const merge = (changed: InterviewQuestion[]) => setQuestions((current) => {
    const byId = new Map(changed.map((q) => [q.id, q]));
    const kept = (current ?? []).map((q) => byId.get(q.id) ?? q);
    return [...kept, ...changed.filter((q) => !kept.some((k) => k.id === q.id))];
  });

  const counts = { pending: 0, approved: 0, retired: 0 };
  for (const q of questions ?? []) counts[q.state] += 1;
  const waiting = (questions ?? []).filter((q) => q.pending_version && q.state !== "retired");

  return <>
    <ImportSection data={data} onImported={() => void load()} />
    <AddQuestion onAdded={(q) => merge([q])} />
    <section className="today-section" aria-labelledby="bank-heading">
      <h2 id="bank-heading">Your questions</h2>
      {error && <Notice notice={{ message: error, action: { label: "Retry", run: () => void load() } }} />}
      {!questions && !error && <Loading />}
      {questions && <>
        <div className="segmented" role="group" aria-label="Show">
          {(["pending", "approved", "retired"] as Filter[]).map((state) => <button key={state} type="button" className={filter === state ? "is-selected" : ""}
            aria-pressed={filter === state} onClick={() => setFilter(state)}>
            {{ pending: "Waiting for review", approved: "Approved", retired: "Retired" }[state]} ({counts[state]})
          </button>)}
        </div>
        {filter !== "retired" && waiting.length > 0 && <Reworded questions={waiting} onDecided={merge} />}
        <QuestionList key={filter} questions={questions.filter((q) => q.state === filter)} filter={filter} onDecided={merge} />
      </>}
    </section>
  </>;
}

function QuestionList({ questions, filter, onDecided }: { questions: InterviewQuestion[]; filter: Filter; onDecided: (q: InterviewQuestion[]) => void }) {
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!questions.length) {
    return <EmptyState title={filter === "pending" ? "Nothing waiting for review" : "No questions here"}>
      {filter === "pending" ? "Imported questions wait here until you approve them for interviews." : "Questions you approve or retire show up here."}
    </EmptyState>;
  }
  const all = selected.size === questions.length;
  const toggle = (id: string) => setSelected((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const decide = async (action: QuestionDecision) => {
    setBusy(true); setError(null);
    try {
      onDecided(await decideQuestions([...selected].map((question_id) => ({ question_id, action })), newRequestId()));
      setSelected(new Set());
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(false); }
  };

  return <>
    {filter !== "retired" && <div className="bulk-bar">
      <label className="checkbox"><input type="checkbox" checked={all} onChange={() => setSelected(all ? new Set() : new Set(questions.map((q) => q.id)))} /> Select all</label>
      {filter === "pending" && <Button type="button" variant="primary" busy={busy} disabled={!selected.size} onClick={() => void decide("approve")}>Approve {selected.size || ""}</Button>}
      <Button type="button" variant="outline" busy={busy} disabled={!selected.size} onClick={() => void decide("retire")}>Retire {selected.size || ""}</Button>
    </div>}
    {error && <p className="field-error" role="alert">{error}</p>}
    <ul className="card-list single question-list">{questions.map((q) => <li key={q.id}>
      <article className="card question-card" aria-label={q.text}>
        {filter !== "retired" && <input type="checkbox" aria-label={`Select: ${q.text}`} checked={selected.has(q.id)} onChange={() => toggle(q.id)} />}
        <div>
          <p>{q.text}</p>
          <small className="muted">{KIND_LABEL(q.kind)} · {q.topic || "No topic"} · {q.level}{q.sources.length ? ` · from ${q.sources.map((s) => s.name).join(", ")}` : ""}</small>
        </div>
      </article>
    </li>)}</ul>
  </>;
}

/** Questions a later import found in other words: keep the old wording, take the new one, or split them. */
function Reworded({ questions, onDecided }: { questions: InterviewQuestion[]; onDecided: (q: InterviewQuestion[]) => void }) {
  const [error, setError] = useState<string | null>(null);
  const decide = async (id: string, action: QuestionDecision) => {
    setError(null);
    try { onDecided(await decideQuestions([{ question_id: id, action }], newRequestId())); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
  };
  return <section aria-labelledby="reworded-heading" className="reworded">
    <h3 id="reworded-heading">Reworded in a later file</h3>
    {error && <p className="field-error" role="alert">{error}</p>}
    <ul className="card-list single">{questions.map((q) => <li key={q.id}><article className="card" aria-label={`Reworded: ${q.text}`}>
      <p><strong>Now:</strong> {q.text}</p>
      <p><strong>New wording:</strong> {q.pending_version!.text}</p>
      <div className="form-actions">
        <Button type="button" variant="outline" onClick={() => void decide(q.id, "approve")}>Use the new wording</Button>
        <Button type="button" onClick={() => void decide(q.id, "reject_version")}>Keep the current one</Button>
        <Button type="button" onClick={() => void decide(q.id, "separate")}>They're different questions</Button>
      </div>
    </article></li>)}</ul>
  </section>;
}

function ImportSection({ data, onImported }: { data: ShellData; onImported: () => void }) {
  const workspaces = data.workspaces ?? [];
  const [workspaceId, setWorkspaceId] = useState("");
  const chosen = workspaceId || workspaces[0]?.id || "";
  const [sources, setSources] = useState<Source[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [useModel, setUseModel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!chosen) return;
    let live = true;
    setSources(null); setPicked(new Set());
    listSources(chosen).then((found) => { if (live) setSources(found); }).catch(() => { if (live) setSources([]); });
    return () => { live = false; };
  }, [chosen]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!picked.size || busy) return;
    setBusy(true); setError(null); setReport(null);
    try {
      let job = await importQuestions({ source_ids: [...picked], use_model: useModel }, newRequestId());
      while (job.state === "queued" || job.state === "running") {
        await new Promise((resolve) => setTimeout(resolve, 1_000));
        job = await getJob(job.id);
      }
      if (job.state !== "succeeded") throw new ApiError({ code: "job_failed", message: job.error?.message ?? "The import didn't finish." });
      setReport(job.result as unknown as ImportReport);
      onImported();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Couldn't import those files.");
    } finally { setBusy(false); }
  };

  return <section className="today-section" aria-labelledby="import-heading">
    <h2 id="import-heading">Import questions from your files</h2>
    <p className="muted">Questions are read from the files' own words. Repeats are recognised, and new ones wait for your review before any interview uses them.</p>
    <form onSubmit={submit}>
      {workspaces.length > 1 && <Field label="Files from workspace">
        <select value={chosen} onChange={(e) => setWorkspaceId(e.target.value)}>{workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}</select>
      </Field>}
      {sources === null && chosen && <Loading />}
      {sources?.length === 0 && <p className="muted">No files in this workspace yet. Add them from the workspace's Material tab.</p>}
      {!!sources?.length && <fieldset className="source-picker">
        <legend>Files</legend>
        {sources.map((s) => <label key={s.id} className="checkbox">
          <input type="checkbox" checked={picked.has(s.id)} onChange={() => setPicked((current) => { const next = new Set(current); if (next.has(s.id)) next.delete(s.id); else next.add(s.id); return next; })} /> {s.name}
        </label>)}
      </fieldset>}
      <label className="checkbox"><input type="checkbox" checked={useModel} onChange={(e) => setUseModel(e.target.checked)} /> Also ask the model to read them (uses your budget)</label>
      <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!picked.size}>Import {picked.size ? `${picked.size} ${picked.size === 1 ? "file" : "files"}` : ""}</Button></div>
    </form>
    {error && <p className="field-error" role="alert">{error}</p>}
    {report && <ImportSummary report={report} />}
  </section>;
}

function ImportSummary({ report }: { report: ImportReport }) {
  return <article className="card import-report" aria-label="Import report" role="status">
    <p><strong>{report.new} new</strong>, {report.versions} reworded, {report.duplicates} already in your bank, from {report.sources} {report.sources === 1 ? "file" : "files"}.</p>
    {!!report.no_questions_found.length && <p className="muted">No questions found in: {report.no_questions_found.join(", ")}. Try again with the model reading them.</p>}
    {!!report.unreadable.length && <p className="muted">Couldn't read: {report.unreadable.join(", ")}.</p>}
    {report.model_problems.map((p) => <p key={p.source} className="muted">{p.source}: {p.reason}</p>)}
  </article>;
}

function AddQuestion({ onAdded }: { onAdded: (q: InterviewQuestion) => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [kind, setKind] = useState<QuestionKind>("dsa");
  const [topic, setTopic] = useState("");
  const [level, setLevel] = useState<InterviewLevel>("basic");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [requestId, setRequestId] = useState(newRequestId);
  const [status, setStatus] = useState("");
  const [focusRequest, setFocusRequest] = useState(0);
  const { contentRef, triggerRef } = useRevealedFormFocus<HTMLElement>(open, focusRequest);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true); setError(null); setStatus("");
    try {
      const added = await addQuestion({ text: text.trim(), kind, topic: topic.trim(), level, reference_notes: reference.trim() }, requestId);
      onAdded(added);
      setStatus(added.state === "approved" ? "Question added to approved questions." : added.state === "pending" ? "Question added; waiting for review." : "Question added.");
      setFocusRequest(value => value + 1);
      setText(""); setReference(""); setRequestId(newRequestId());
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't add the question."); }
    finally { setBusy(false); }
  };

  if (!open) return <div ref={triggerRef} className="form-actions"><Button type="button" variant="outline" onClick={() => setOpen(true)}>Add a question yourself</Button></div>;
  return <section ref={contentRef} className="today-section question-entry" aria-labelledby="add-question-heading">
    <h2 id="add-question-heading">Add a question</h2>
    <form noValidate onSubmit={submit} onChange={() => { setRequestId(newRequestId()); setStatus(""); }}>
      <fieldset className="question-entry-fields" disabled={busy}><legend className="sr-only">Question details</legend>
      <Field label="Question"><textarea rows={2} maxLength={600} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <div className="interview-setup">
        <Field label="Kind"><select value={kind} onChange={(e) => setKind(e.target.value as QuestionKind)}>{KINDS.map((k) => <option key={k} value={k}>{KIND_TITLES[k]}</option>)}</select></Field>
        <Field label="Topic"><input maxLength={200} value={topic} onChange={(e) => setTopic(e.target.value)} /></Field>
        <Field label="Level"><select value={level} onChange={(e) => setLevel(e.target.value as InterviewLevel)}>
          <option value="basic">Basic</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></Field>
      </div>
      <Field label="Reference notes" hint="Only the interviewer sees these, to judge your answer. Never shown before the interview ends.">
        <textarea rows={2} maxLength={8000} value={reference} onChange={(e) => setReference(e.target.value)} />
      </Field>
      <div className="form-actions">
        <Button type="submit" variant="primary" busy={busy} disabled={!text.trim()}>Add question</Button>
        <Button type="button" onClick={() => setOpen(false)}>Close</Button>
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
      <p role="status">{status}</p>
      </fieldset>
    </form>
  </section>;
}
