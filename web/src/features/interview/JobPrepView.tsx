import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import { adoptJobPrep, createJobPrep, deleteJobPrep, getJobPrep, listJobPreps, type GapLevel, type JobPrep, type JobPrepSummary } from "../../api/jobPreps";
import { Link, navigate, paths } from "../../router";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import type { ShellData } from "../workspaces/WorkspaceShell";
import "./job-prep.css";

const POLL_MS = 3_000;
const LEVEL: Record<GapLevel, string> = { none: "No evidence yet", some: "Some evidence", strong: "Solid" };
const KIND_LABEL = { learn: "Learn", practice: "Practise", dsa: "DSA", mock: "Mock interview" } as const;

/** Prep for a specific job: paste the posting, see what your records show, plan 1-3 weeks. */
export function JobPrepView({ prepId, data }: { prepId: string | null; data: ShellData }) {
  return prepId ? <JobPrepDetail key={prepId} prepId={prepId} /> : <JobPrepHome data={data} />;
}

function JobPrepHome({ data }: { data: ShellData }) {
  const [preps, setPreps] = useState<JobPrepSummary[] | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [posting, setPosting] = useState("");
  const [weeks, setWeeks] = useState(2);
  const [workspaceId, setWorkspaceId] = useState("");
  const [busy, setBusy] = useState(false);
  const workspaces = data.workspaces ?? [];
  const chosen = workspaceId || workspaces.find((w) => /interview/i.test(w.title))?.id || workspaces[0]?.id || "";

  useEffect(() => {
    const controller = new AbortController();
    listJobPreps(controller.signal).then(setPreps, (failure) => {
      if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load your job preps." });
    });
    return () => controller.abort();
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !chosen) return;
    setBusy(true); setNotice(null);
    try {
      const made = await createJobPrep({ workspace_id: chosen, title: title.trim(), company: company.trim() || null, description: posting, weeks });
      navigate(paths.jobPrep(made.id));
    } catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't start the gap map." }); }
    finally { setBusy(false); }
  };

  return <div className="job-prep">
    <section className="today-section" aria-labelledby="job-prep-new">
      <h2 id="job-prep-new">Prep for a specific job</h2>
      <p className="muted">Paste a job posting. You get the skills it asks for, what your own notes, practice and interviews show for each, and a plan for the weeks before the interview. Nothing is added to your goals until you say so.</p>
      <form className="job-prep-form" onSubmit={(e) => void submit(e)}>
        <div className="job-prep-row">
          <Field label="Job title"><input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={120} placeholder="Backend Engineer" /></Field>
          <Field label="Company (optional)"><input value={company} onChange={(e) => setCompany(e.target.value)} maxLength={120} /></Field>
        </div>
        <Field label="Job posting" hint="The whole posting, requirements and nice-to-haves included."><textarea value={posting} onChange={(e) => setPosting(e.target.value)} required rows={10} maxLength={20_000} /></Field>
        <div className="job-prep-row">
          <Field label="Weeks until the interview"><select value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}>
            <option value={1}>1 week</option><option value={2}>2 weeks</option><option value={3}>3 weeks</option>
          </select></Field>
          {workspaces.length > 1 && <Field label="Workspace for the plan"><select value={chosen} onChange={(e) => setWorkspaceId(e.target.value)}>
            {workspaces.map((w) => <option key={w.id} value={w.id}>{w.title}</option>)}
          </select></Field>}
        </div>
        {notice && <Notice notice={notice} />}
        {!workspaces.length && data.workspaces !== null && <p className="muted">Make a workspace first; the plan's goal lives in one.</p>}
        <div className="form-actions"><Button type="submit" variant="primary" busy={busy} disabled={!title.trim() || posting.trim().length < 200 || !chosen}>Make my gap map</Button></div>
      </form>
    </section>
    {preps === null ? (!notice && <Loading label="Loading job preps…" />) : preps.length > 0 && <section className="today-section" aria-labelledby="job-prep-past">
      <h2 id="job-prep-past">Your job preps</h2>
      <ul className="job-prep-list">{preps.map((p) => <li key={p.id}>
        <Link to={paths.jobPrep(p.id)}>{p.title}{p.company ? ` at ${p.company}` : ""}</Link>
        <small>{p.state === "analysing" ? "Making the gap map…" : p.state === "failed" ? "Couldn't be made" : `${p.gaps.none} gaps, ${p.gaps.some} partial, ${p.gaps.strong} solid · ${p.weeks} ${p.weeks === 1 ? "week" : "weeks"}${p.goal_id ? " · in your goals" : ""}`}</small>
      </li>)}</ul>
    </section>}
  </div>;
}

function JobPrepDetail({ prepId }: { prepId: string }) {
  const [prep, setPrep] = useState<JobPrep | null>(null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [busy, setBusy] = useState<"adopt" | "delete" | null>(null);
  const [status, setStatus] = useState("");
  const reader = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    reader.current?.abort();
    const controller = new AbortController(); reader.current = controller;
    try { const found = await getJobPrep(prepId, controller.signal); if (!controller.signal.aborted) { setPrep(found); setNotice(null); } }
    catch (failure) { if (!controller.signal.aborted) setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't open this job prep.", action: { label: "Retry", run: () => void load() } }); }
  }, [prepId]);
  useEffect(() => { void load(); return () => reader.current?.abort(); }, [load]);
  useEffect(() => {
    if (prep?.state !== "analysing") return;
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [prep?.state, load]);

  const adopt = async () => {
    if (!prep) return;
    setBusy("adopt"); setStatus(""); setNotice(null);
    try { setPrep(await adoptJobPrep(prep.id)); setStatus(`Added to your goals: ${prep.plan.length} steps, each due at the end of its week. They show on Today and Plan.`); }
    catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't add the plan." }); }
    finally { setBusy(null); }
  };
  const remove = async () => {
    if (!prep) return;
    setBusy("delete");
    try { await deleteJobPrep(prep.id); navigate(paths.jobPreps); }
    catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't forget it." }); setBusy(null); }
  };

  if (!prep) return notice ? <Notice notice={notice} /> : <Loading label="Opening the job prep…" />;
  const heading = `${prep.title}${prep.company ? ` at ${prep.company}` : ""}`;
  const weeks = Array.from({ length: prep.weeks }, (_, i) => i + 1);
  const labels = Object.fromEntries(prep.skills.map((s) => [s.key, s.label]));
  return <article className="job-prep" aria-labelledby="job-prep-title">
    <p><Link to={paths.jobPreps}>All job preps</Link></p>
    <h2 id="job-prep-title" tabIndex={-1}>{heading}</h2>
    {prep.role && <p className="muted">{prep.role}</p>}
    {notice && <Notice notice={notice} />}
    {prep.state === "analysing" && <Loading label="Reading the posting and your records…" />}
    {prep.state === "failed" && <p className="connection-error">{prep.problem ?? "The gap map couldn't be made."}</p>}
    {prep.state === "ready" && <>
      <section aria-labelledby="job-prep-gaps">
        <h3 id="job-prep-gaps">Gap map</h3>
        {prep.skills.length === 0 ? <p className="muted">No skills from the usual backend interview list were named in this posting. The plan below rehearses a general round.</p>
          : <table className="score-table job-gaps">
            <caption className="sr-only">Skills the posting asks for and what your records show</caption>
            <thead><tr><th scope="col">Skill</th><th scope="col">Asked for</th><th scope="col">Your records</th></tr></thead>
            <tbody>{prep.skills.map((s) => <tr key={s.key} className={`gap-${s.evidence.level}`}>
              <th scope="row">{s.label}</th>
              <td>{s.must ? "Required" : "Nice to have"}</td>
              <td><span className="gap-level">{LEVEL[s.evidence.level]}</span> <span className="muted">{s.evidence.why}</span></td>
            </tr>)}</tbody>
          </table>}
        <p className="muted">{prep.found_by === "model" ? "Skills read from the posting by the model, each quoted from it." : "Skills matched from a fixed list of backend interview topics (no model used)."} Evidence is counted from your notes, sources, practised answers, recall questions and scored interviews; it's a guide, not a prediction.</p>
      </section>
      <section aria-labelledby="job-prep-plan">
        <h3 id="job-prep-plan">Plan</h3>
        {weeks.map((week) => <div key={week} className="job-week">
          <h4>Week {week}</h4>
          <ul>{prep.plan.filter((item) => item.week === week).map((item, i) => <li key={i}>
            <span className={`plan-kind plan-${item.kind}`}>{KIND_LABEL[item.kind]}</span> <strong>{item.title}</strong> <span className="muted">· {item.minutes} min{item.skill && labels[item.skill] && !item.title.includes(labels[item.skill]) ? ` · ${labels[item.skill]}` : ""}</span>
            <small>{item.how}</small>
          </li>)}</ul>
        </div>)}
        {prep.later.length > 0 && <p className="muted">No room this time for: {prep.later.join(", ")}. A longer plan fits them.</p>}
        <div className="form-actions">
          {prep.goal_id ? <p role="status">This plan is in your goals.</p>
            : <Button variant="primary" busy={busy === "adopt"} disabled={!!busy} onClick={() => void adopt()}>Add this plan to my goals</Button>}
          <Button variant="outline" busy={busy === "delete"} disabled={!!busy} onClick={() => void remove()}>Forget this posting</Button>
        </div>
        <p className="muted" role="status">{status}</p>
      </section>
    </>}
  </article>;
}
