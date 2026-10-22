import { useId, useState } from "react";
import { ApiError, decideCheckInProposal, openWeeklyCheckIn } from "../../api/client";
import type { CheckIn, CheckInProposal, Goal } from "../../api/contracts";
import { Button } from "../../ui/Button";

const CHANGE: Record<Goal["state"], string> = { active: "Make it active again", paused: "Pause it for now", achieved: "Mark it achieved", dropped: "Let it go" };

/** This week's look back: what got done per goal, and goal changes the owner can take or leave. */
export function WeeklyCheckIn({ onGoalsChanged }: { onGoalsChanged?: () => void }) {
  const headingId = useId();
  const [checkin, setCheckin] = useState<CheckIn | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const open = async () => {
    setBusy("open"); setError(null);
    try { setCheckin(await openWeeklyCheckIn()); }
    catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't open the check-in."); }
    finally { setBusy(null); }
  };
  const decide = async (proposal: CheckInProposal, decision: "accept" | "decline") => {
    if (!checkin) return;
    setBusy(proposal.id); setError(null);
    try {
      const next = await decideCheckInProposal(checkin.id, proposal.id, decision);
      setCheckin({ ...checkin, proposals: checkin.proposals.map((p) => (p.id === next.id ? next : p)) });
      if (decision === "accept") onGoalsChanged?.();
    } catch (failure) { setError(failure instanceof ApiError ? failure.message : "Couldn't save that."); }
    finally { setBusy(null); }
  };
  const goalTitle = (id: string) => checkin?.summary.goals.find((g) => g.goal_id === id)?.title ?? "A goal";

  return <section className="settings-section" aria-labelledby={headingId}>
    <h2 id={headingId}>Weekly check-in</h2>
    {!checkin && <>
      <p className="section-intro">A short look at the week: what moved, and whether any goal needs a change.</p>
      <Button type="button" variant="outline" busy={busy === "open"} onClick={() => void open()}>Open this week's check-in</Button>
    </>}
    {checkin && <>
      <p className="section-intro">Week of {checkin.week_start}.</p>
      {checkin.summary.goals.length === 0 && <p className="muted">No goals yet this week.</p>}
      <ul className="checkin-goals">
        {checkin.summary.goals.map((goal) => <li key={goal.goal_id}>
          <strong>{goal.title}</strong>{goal.personal && <span className="badge">Personal</span>}
          <small>{goal.completed.length ? `Done: ${goal.completed.join(", ")}` : "Nothing finished"}{goal.dropped.length ? ` · Let go: ${goal.dropped.join(", ")}` : ""}</small>
        </li>)}
      </ul>
      {checkin.proposals.map((proposal) => <article key={proposal.id} className="card proposal" aria-label={`${goalTitle(proposal.goal_id)}: ${CHANGE[proposal.change]}`}>
        <p className="eyebrow">{goalTitle(proposal.goal_id)}</p>
        <h3>{CHANGE[proposal.change]}</h3>
        <p className="card-reason">{proposal.reason}</p>
        {proposal.state === "suggested"
          ? <div className="card-actions">
            <Button type="button" variant="primary" busy={busy === proposal.id} disabled={busy !== null} onClick={() => void decide(proposal, "accept")}>Accept</Button>
            <Button type="button" disabled={busy !== null} onClick={() => void decide(proposal, "decline")}>Keep as is</Button>
          </div>
          : <p className="muted" role="status">{proposal.state === "accepted" ? "Done." : "Kept as is."}</p>}
      </article>)}
    </>}
    {error && <p className="field-error" role="alert">{error}</p>}
  </section>;
}
