import { useEffect, useState } from "react";
import { getInterview, getInterviewFeedback, listInterviews } from "../../api/client";
import { listDebriefEvidence, type EvidenceEntry, type EvidenceRef } from "../../api/debrief";
import { getDsaSession, listDsaLog } from "../../api/dsa";
import { Link, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Loading, Notice } from "../../ui/Notice";

export function DebriefEvidence({ refs, text, onClose, correction }: { refs: EvidenceRef[]; text: string; onClose: () => void; correction?: { busy: boolean; inFlight: boolean; correct: () => void } }) {
  const [entries, setEntries] = useState<EvidenceEntry[] | null>(null); const [error, setError] = useState(false); const [version, setVersion] = useState(0);
  const refKey = JSON.stringify(refs);
  useEffect(() => {
    const controller = new AbortController(); setError(false); setEntries(null);
    listDebriefEvidence(controller.signal, refs).then((all) => { if (!controller.signal.aborted) setEntries(all); }, () => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [version, refKey]);
  return <Dialog title="Debrief evidence" onClose={onClose} sheet busy={correction?.inFlight}>
    <p>{text}</p>
    {error ? <Notice notice={{ message: "Couldn't load the cited records.", action: { label: "Retry evidence", run: () => setVersion((v) => v + 1) } }} /> : entries === null ? <Loading label="Loading cited records…" /> : <ul className="plain-list debrief-evidence-list">
      {refs.map((ref) => {
        const entry = entries.find((e) => e.ref.kind === ref.kind && e.ref.id === ref.id);
        return <li key={`${ref.kind}:${ref.id}`}><p className="eyebrow">{ref.kind.replaceAll("_", " ")} · {entry?.day ?? "Record unavailable"}</p>
          {entry ? <><h3>{entry.label}</h3>{entry.quote && <blockquote>{entry.quote}</blockquote>}{entry.note && <p>{entry.note}</p>}<SourceLink entry={entry} /></> : <p className="muted">This record may have been deleted, corrected, or be outside the 90-day evidence window.</p>}
          <small className="muted">Record: {ref.id}</small>
        </li>;
      })}
    </ul>}
    {correction && <div className="debrief-correction"><p>That's not right removes this line. Its cited records will stop counting in future debriefs.</p><Button variant="outline" disabled={correction.busy} onClick={correction.correct}>That's not right</Button></div>}
  </Dialog>;
}

/** Question, review and problem IDs are never treated as session or note IDs. */
function SourceLink({ entry }: { entry: EvidenceEntry }) {
  const [link, setLink] = useState<{ to: string; label: string } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [resolving, setResolving] = useState(true); const [version, setVersion] = useState(0);
  const exactSession = !!entry.session_id && ["dsa_event", "interview_score"].includes(entry.ref.kind);
  useEffect(() => {
    let live = true; const controller = new AbortController(); setLink(null); setFailure(null); setResolving(true);
    const resolve = async () => {
      const { kind, id } = entry.ref;
      if (kind === "review_mark" && entry.note_id && entry.review_id) return { to: paths.noteReview(entry.note_id, entry.review_id, id), label: "Open cited note review" };
      if (kind === "lab_run") {
        const lab = entry.categories.find((c) => c.startsWith("lab:"))?.slice(4);
        if (lab) return { to: paths.lab(entry.workspace_id, lab, id), label: "Open cited lab result" };
      }
      if (kind === "dsa_session" || kind === "dsa_recap") {
        const s = await getDsaSession(kind === "dsa_recap" ? id.split(":")[0] : id);
        return { to: paths.thread(s.workspace_id, s.thread_id), label: "Open DSA recap" };
      }
      if (kind === "dsa_event" && entry.session_id) {
        const s = await getDsaSession(entry.session_id, controller.signal);
        if (s.id !== entry.session_id || s.workspace_id !== entry.workspace_id) return null;
        return { to: paths.thread(s.workspace_id, s.thread_id), label: "Open DSA recap" };
      }
      if (kind === "interview_score" && entry.session_id) {
        const s = await getInterview(entry.session_id, controller.signal);
        if (s.id !== entry.session_id || s.workspace_id !== entry.workspace_id || !["completed", "ended", "expired"].includes(s.state)) return null;
        return { to: paths.interviewSession(s.id), label: "Open interview feedback" };
      }
      if (kind === "dsa_event") {
        const problemId = entry.item.startsWith("p:") ? entry.item.slice(2) : null;
        const candidates = (await listDsaLog()).filter((s) => s.state === "ended" && s.problem_id === problemId);
        // Resolve the event itself rather than selecting an arbitrary attempt on this problem.
        for (const c of candidates) {
          if (!live) return null;
          const s = await getDsaSession(c.session_id);
          if (s.events.some((e) => String(e.id) === id)) return { to: paths.thread(s.workspace_id, s.thread_id), label: "Open DSA recap" };
        }
      }
      if (kind === "interview_score") {
        const sessions = (await listInterviews(entry.workspace_id)).filter((s) => ["completed", "ended", "expired"].includes(s.state));
        for (const s of sessions) {
          if (!live) return null;
          const feedback = await getInterviewFeedback(s.id);
          if (feedback.reviews.some((r) => r.scores.some((score) => score.id === id))) return { to: paths.interviewSession(s.id), label: "Open interview feedback" };
        }
      }
      return null;
    };
    void resolve().then((found) => {
      if (!live) return; setLink(found); setResolving(false);
      if (exactSession && !found) setFailure("The cited session isn't available in this workspace.");
    }, () => { if (live) { setLink(null); setResolving(false); if (exactSession) setFailure("Couldn't check the cited session. The evidence above is still available."); } });
    return () => { live = false; controller.abort(); };
  }, [entry, version]);
  if (exactSession && resolving) return <Loading label="Checking the cited session…" />;
  if (failure) return <Notice notice={{ message: failure, action: { label: "Retry cited session", run: () => setVersion(v => v + 1) } }} />;
  if (link) return <p><Link to={link.to}>{link.label}</Link></p>;
  if (entry.source === "note_review") return <p className="muted">The cited note review is shown above. Opening the original note needs its note ID, which this evidence response does not supply.</p>;
  if (entry.source === "lab") return <p className="muted">The cited lab result is shown above. This record lacks a lab identifier for opening its stored result.</p>;
  return <p><Link to={paths.view(entry.workspace_id, entry.source === "workshop" || entry.source === "lab" ? "workshops" : "practice")}>Open {entry.source === "workshop" || entry.source === "lab" ? "workshops" : "workspace practice"}</Link></p>;
}
