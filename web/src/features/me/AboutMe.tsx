import { useCallback, useEffect, useState } from "react";
import { ApiError, getProfile } from "../../api/client";
import type { ProfileResponse } from "../../api/contracts";
import { Link } from "../../router";
import { Loading, Notice } from "../../ui/Notice";
import { FIELD_LABEL, ProposalCard } from "../inbox/InboxView";
import { ROUTINE, WEEKDAYS } from "./Onboarding";

export function useProfile() {
  const [about, setAbout] = useState<ProfileResponse | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(async () => {
    setError(null);
    try { setAbout(await getProfile()); }
    catch (failure) { setError(failure instanceof ApiError ? failure : new ApiError({ code: "offline", message: "Couldn't load About me." })); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  return { about, error, load };
}

/** About me, with the assistant's proposed changes waiting right beside it. */
export function AboutMe() {
  const { about, error, load } = useProfile();
  if (error) return <Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} />;
  if (!about) return <Loading />;
  const { profile } = about;
  return <section className="card about-me" aria-labelledby="about-heading">
    <div className="card-head"><h2 id="about-heading">About me</h2><Link className="button button-outline" to="/onboarding">Update</Link></div>
    <dl className="about-facts">
      <div><dt>{FIELD_LABEL.work_hours}</dt><dd>{WEEKDAYS.filter((d) => profile.work_hours[d.id]).map((d) => `${d.label} ${profile.work_hours[d.id]!.start}–${profile.work_hours[d.id]!.end}`).join(", ") || "Not set"}</dd></div>
      <div><dt>{FIELD_LABEL.routine}</dt><dd>{ROUTINE.filter((a) => profile.routine[a.id]).map((a) => `${a.label} ${profile.routine[a.id]}`).join(", ") || "Not set"}</dd></div>
      <div><dt>{FIELD_LABEL.weekly_availability}</dt><dd>{profile.weekly_availability.mon !== undefined ? `${profile.weekly_availability.mon} min weekdays, ${profile.weekly_availability.sat ?? 0} min weekends` : "Not set"}</dd></div>
      <div><dt>{FIELD_LABEL.goals}</dt><dd>{profile.goals.join(" · ") || "None yet"}</dd></div>
      <div><dt>Style</dt><dd>{cap(profile.directness)}, {cap(profile.language)}</dd></div>
    </dl>
    {about.proposals.length > 0 && <div className="proposals">
      <h3>Proposed changes</h3>
      <p className="muted">Nothing changes until you accept it.</p>
      {about.proposals.map((proposal) => <ProposalCard key={proposal.id} proposal={proposal} profileRevision={profile.revision}
        onResolved={() => void load()} onStale={() => void load()} />)}
    </div>}
  </section>;
}

const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
