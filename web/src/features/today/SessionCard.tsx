import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, dueRecall } from "../../api/client";
import type { RecallItem } from "../../api/contracts";
import { closeSession, startLearn, startSession, stepSession, todaySession, type DailySession, type SessionPart } from "../../api/maps";
import { Link, navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Notice } from "../../ui/Notice";
import { RecallCard } from "./RecallCard";
import "./session.css";

const LENGTHS = [15, 30, 45, 60];

/**
 * Today's session (whole-app plan R5): one sitting planned from what is recorded. A warm-up of
 * the weakest due recall, one topic in Learn mode, one practice item, and a closing line. Hidden
 * when there is nothing to do but close.
 */
export function SessionCard() {
  const [session, setSession] = useState<DailySession | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    todaySession().then((found) => { if (live) { setSession(found); setError(null); } }).catch((failure) => {
      if (!live) return;
      if (failure instanceof ApiError && failure.code === "not_found") setSession(null);
      else setError(failure instanceof ApiError ? failure.message : "Couldn't plan today's session. Everything else on Today still works.");
    });
    return () => { live = false; };
  }, [version]);
  const act = async (run: () => Promise<DailySession>) => {
    setBusy(true);
    try { setSession(await run()); setError(null); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "That didn't go through. Try again."); }
    finally { setBusy(false); }
  };
  if (error && !session) return <section className="today-section"><Notice notice={{ message: error, action: { label: "Retry today's session", run: () => setVersion((v) => v + 1) } }} /></section>;
  if (!session || session.parts.every((p) => p.kind === "close")) return null;
  const total = session.parts.reduce((sum, p) => sum + p.minutes, 0);
  return <section className="today-section session-card" aria-labelledby="session-heading">
    <div className="card-head">
      <h2 id="session-heading">Today's session</h2>
      <span className="muted">About {total} minutes</span>
    </div>
    <Notice notice={error ? { message: error } : null} />
    {session.state === "planned" && <div className="session-length" role="group" aria-label="Session length">
      {LENGTHS.map((m) => <Button key={m} variant={m === session.minutes ? "primary" : "outline"} aria-pressed={m === session.minutes} disabled={busy} onClick={() => void act(() => todaySession(session.workspace_id, m))}>{m} min</Button>)}
    </div>}
    <ol className="session-parts">
      {session.parts.map((part, index) => {
        const state = session.state === "closed" ? "done" : session.state === "planned" ? "planned" : index < session.step ? "done" : index === session.step ? "current" : "planned";
        return <li key={`${part.kind}:${index}`} className={`session-part session-part-${state}`} aria-current={state === "current" ? "step" : undefined}>
          <div className="session-part-head"><strong>{part.title}</strong><span className="muted">{part.minutes} min{state === "done" ? " · done" : ""}</span></div>
          {state === "current" && <PartBody part={part} session={session} busy={busy} onNext={() => void act(() => stepSession(session.id, index))} onClose={(note) => void act(() => closeSession(session.id, note))} />}
        </li>;
      })}
    </ol>
    {session.state === "planned" && <Button variant="primary" busy={busy} onClick={() => void act(() => startSession(session.id))}>Start the session</Button>}
    {session.state === "closed" && <p className="muted">Closed for today{session.note ? `: “${session.note}”` : "."}</p>}
  </section>;
}

function PartBody({ part, session, busy, onNext, onClose }: { part: SessionPart; session: DailySession; busy: boolean; onNext: () => void; onClose: (note: string) => void }) {
  const next = <Button variant="outline" disabled={busy} onClick={onNext}>Done, next part</Button>;
  switch (part.kind) {
    case "warm_up": return <WarmUp part={part} workspaceId={session.workspace_id}>{next}</WarmUp>;
    case "learn": return <LearnPart part={part} session={session}>{next}</LearnPart>;
    case "dsa_revisit": return <div><p>{part.text}</p><p className="session-actions"><Link className="button button-primary" to={paths.dsaSetup(session.workspace_id, part.problem_id)}>Open the problem</Link>{next}</p></div>;
    case "interview_question": return <div><blockquote>{part.text}</blockquote><p className="muted">About {part.chance}% chance of a good answer today. Answer it aloud or in writing, then compare with your last feedback.</p><p className="session-actions"><Link className="button button-primary" to={paths.interview}>Open interview practice</Link>{next}</p></div>;
    case "lab": return <div><p className="session-actions"><Link className="button button-primary" to={paths.lab(session.workspace_id, part.lab_id)}>Open the lab</Link>{next}</p></div>;
    case "task": return <div><p>From today's debrief.</p><p className="session-actions">{next}</p></div>;
    case "close": return <CloseForm busy={busy} onClose={onClose} />;
  }
}

function WarmUp({ part, workspaceId, children }: { part: Extract<SessionPart, { kind: "warm_up" }>; workspaceId: string; children: ReactNode }) {
  const [items, setItems] = useState<RecallItem[] | null>(null);
  useEffect(() => {
    let live = true;
    dueRecall(workspaceId).then((due) => { if (live) setItems(due); }).catch(() => { if (live) setItems([]); });
    return () => { live = false; };
  }, [workspaceId]);
  const byId = new Map((items ?? []).map((i) => [i.id, i]));
  return <div>
    <p className="muted">Weakest first, mixed across topics.</p>
    <ol className="session-recall">{part.items.map((q) => {
      const item = byId.get(q.recall_id);
      return <li key={q.recall_id}>{item ? <RecallCard item={item} /> : <span>{q.question}{q.topic ? <span className="muted"> · {q.topic}</span> : null}</span>}</li>;
    })}</ol>
    <p className="session-actions">{children}</p>
  </div>;
}

function LearnPart({ part, session, children }: { part: Extract<SessionPart, { kind: "learn" }>; session: DailySession; children: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = async () => {
    setBusy(true);
    try {
      const learn = await startLearn(part.node_id, `session:${session.id}:${part.node_id}`);
      navigate(paths.thread(learn.workspace_id, learn.thread_id));
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't open Learn mode."); setBusy(false); }
  };
  return <div>
    <p>{part.map_title}: {part.why} Learn mode goes warm-up, explain, check, wrap, one step at a time.</p>
    <Notice notice={error ? { message: error } : null} />
    <p className="session-actions"><Button variant="primary" busy={busy} onClick={() => void open()}>Learn it now</Button>{children}</p>
  </div>;
}

function CloseForm({ busy, onClose }: { busy: boolean; onClose: (note: string) => void }) {
  const [note, setNote] = useState("");
  const submit = (event: FormEvent) => { event.preventDefault(); onClose(note.trim()); };
  return <form onSubmit={submit} noValidate className="session-close">
    <Field label="One line on how it went (optional)"><input maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What clicked, what didn't" /></Field>
    <Button type="submit" variant="primary" disabled={busy}>Close the session</Button>
  </form>;
}
