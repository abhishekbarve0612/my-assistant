import { useEffect, useState } from "react";
import { acceptInterviewSuggestion, ApiError, getReadiness, newRequestId, startInterview } from "../../api/client";
import type { Readiness, ReadinessItem, ReadinessSuggestion } from "../../api/contracts";
import { navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

/**
 * Readiness: median practice scores per kind, with how much evidence they rest on, and gaps
 * offered as suggestions. Suggestions are only stored when the owner takes one on.
 */
export function ReadinessPanel() {
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getReadiness().then((found) => { if (live) setReadiness(found); })
      .catch((failure) => { if (live) setError(failure instanceof ApiError ? failure.message : "Couldn't load readiness."); });
    return () => { live = false; };
  }, []);

  if (error) return <Notice notice={{ message: error }} />;
  if (!readiness) return null;
  return <section className="today-section" aria-labelledby="readiness-heading">
    <h2 id="readiness-heading">Readiness</h2>
    {!readiness.items.length
      ? <p className="muted">No scored interviews yet. Readiness appears here after your first feedback.</p>
      : <>
        <div className="readiness-grid">{readiness.items.map((item) => <ReadinessCard key={item.kind} item={item} />)}</div>
        <p className="muted">{readiness.note}</p>
      </>}
    {!!readiness.suggestions.length && <>
      <h3>Suggested next steps</h3>
      <ul className="card-list single">{readiness.suggestions.map((s) => <li key={s.review_id}><SuggestionCard suggestion={s} /></li>)}</ul>
    </>}
  </section>;
}

export function ReadinessCard({ item, compact = false }: { item: ReadinessItem; compact?: boolean }) {
  return <article className="card readiness-card" aria-label={`${item.title} readiness`}>
    <h3>{item.title}</h3>
    <p className={`confidence confidence-${item.confidence.label}`}>{item.confidence.text}</p>
    <dl className="readiness-dimensions">
      {item.dimensions.map((d) => <div key={d.dimension}>
        <dt>{d.label}</dt>
        <dd><span className="score-bar" aria-hidden="true"><span style={{ width: `${(d.median / 4) * 100}%` }} /></span>{d.median}/4 <small>({d.count})</small></dd>
      </div>)}
    </dl>
    {!compact && item.topics.length > 1 && <details>
      <summary>By topic</summary>
      <ul className="plain-list">{item.topics.map((t) => <li key={t.topic}>
        <strong>{t.topic || "No topic"}</strong>: {t.sessions} {t.sessions === 1 ? "session" : "sessions"} · {t.confidence.text}
      </li>)}</ul>
    </details>}
  </article>;
}

function SuggestionCard({ suggestion }: { suggestion: ReadinessSuggestion }) {
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [error, setError] = useState<string | null>(null);
  const [requestId] = useState(newRequestId);
  const [retryId] = useState(newRequestId);
  const [retrying, setRetrying] = useState(false);
  const retry = async () => {
    setRetrying(true); setError(null);
    try {
      const session = await startInterview({ workspace_id: suggestion.workspace_id, kind: suggestion.kind, mode: "practice", question_ids: [suggestion.retry_question_id] }, retryId);
      navigate(paths.interviewSession(session.id));
    } catch (failure) { setRetrying(false); setError(failure instanceof ApiError ? failure.message : "Couldn't start the retry."); }
  };
  const accept = async () => {
    setState("busy"); setError(null);
    try { await acceptInterviewSuggestion(suggestion.review_id, null, requestId); setState("done"); }
    catch (failure) { setState("idle"); setError(failure instanceof ApiError ? failure.message : "Couldn't add it."); }
  };
  return <article className="card" aria-label={suggestion.title}>
    <p><strong>{suggestion.title}</strong></p>
    <p className="muted">{suggestion.reason}</p>
    {!!suggestion.material.length && <p>Review: {suggestion.material.map((m) => m.heading ? `${m.title} – ${m.heading}` : m.title).join("; ")}</p>}
    <div className="form-actions">
      {state === "done"
        ? <span role="status">Added to your to-dos.</span>
        : <Button type="button" variant="outline" busy={state === "busy"} onClick={() => void accept()}>Add to my to-dos</Button>}
      <Button type="button" busy={retrying} onClick={() => void retry()}>Retry the question</Button>
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
  </article>;
}
