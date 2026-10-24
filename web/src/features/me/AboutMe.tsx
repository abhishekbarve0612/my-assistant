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
  const profile = about?.profile;
  return <section className="card about-me" aria-labelledby="about-heading">
    <div className="card-head"><h2 id="about-heading" tabIndex={-1}>About me</h2>{about && <Link className="button button-outline" to="/onboarding">Update</Link>}</div>
    <Notice notice={error ? { message: error.message, action: { label: "Retry", run: () => void load() } } : null} />
    {!about && !error && <Loading label="Loading About me…" />}
    {about && profile && <>
    <p className="muted">{cap(profile.directness)} feedback · {cap(profile.language)}</p>
    <details className="profile-details">
    <summary>View profile details</summary>
    <dl className="about-facts">
      <div><dt>{FIELD_LABEL.work_hours}</dt><dd>{Object.keys(profile.work_hours).length
        ? <ul className="profile-schedule" aria-label="Work hours">{WEEKDAYS.filter((day) => profile.work_hours[day.id]).map((day) => <li key={day.id}><span>{day.label}</span><span>{profile.work_hours[day.id]!.start}–{profile.work_hours[day.id]!.end}</span></li>)}</ul>
        : "Not set"}</dd></div>
      <div><dt>{FIELD_LABEL.routine}</dt><dd>{Object.keys(profile.routine).length
        ? <ul className="profile-routine" aria-label="Routine">{ROUTINE.filter((anchor) => profile.routine[anchor.id]).map((anchor) => <li key={anchor.id}><span>{anchor.label}</span><span>{profile.routine[anchor.id]}</span></li>)}</ul>
        : "Not set"}</dd></div>
      <div><dt>{FIELD_LABEL.weekly_availability}</dt><dd>{profile.weekly_availability.mon !== undefined ? `${profile.weekly_availability.mon} min weekdays, ${profile.weekly_availability.sat ?? 0} min weekends` : "Not set"}</dd></div>
      <div><dt>{FIELD_LABEL.goals}</dt><dd>{profile.goals.length ? <ul className="profile-goals">{profile.goals.map((goal, index) => <li key={index}>{goal}</li>)}</ul> : "None yet"}</dd></div>
      <div><dt>Style</dt><dd>{cap(profile.directness)}, {cap(profile.language)}</dd></div>
    </dl>
    </details>
    {about.proposals.length > 0 && <div className="proposals">
      <h3>Proposed changes</h3>
      <p className="muted">Nothing changes until you accept it.</p>
      {about.proposals.map((proposal) => <ProposalCard key={proposal.id} proposal={proposal} profileRevision={profile.revision}
        onResolved={() => void load()} onStale={() => void load()} />)}
    </div>}
    </>}
  </section>;
}

const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
