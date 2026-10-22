import { useCallback, useEffect, useState } from "react";
import { ApiError, getProfile } from "../../api/client";
import type { ProfileResponse } from "../../api/contracts";
import { Link, navigate } from "../../router";
import { EmptyState, Loading, Notice } from "../../ui/Notice";
import { FIELD_LABEL } from "../inbox/InboxView";
import { Onboarding, ROUTINE, WEEKDAYS } from "./Onboarding";

function useProfile() {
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

/** Me: About me now; routine, personal goals, and reflections arrive with plan Task 20. */
export function MeView() {
  const { about, error, load } = useProfile();
  return <section className="page">
    <header className="page-header"><h1>Me</h1><p>What the assistant knows about you. It only changes when you change it or accept a proposal.</p></header>
    {error?.code === "route_missing" && <EmptyState title="About me isn't available yet">It opens once the profile service is installed.</EmptyState>}
    {error && error.code !== "route_missing" && <Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} />}
    {!about && !error && <Loading />}
    {about && <section className="card about-me" aria-labelledby="about-heading">
      <div className="card-head"><h2 id="about-heading">About me</h2><Link className="button button-outline" to="/onboarding">Update</Link></div>
      <dl className="about-facts">
        <div><dt>{FIELD_LABEL.work_hours}</dt><dd>{WEEKDAYS.filter((d) => about.profile.work_hours[d.id]).map((d) => `${d.label} ${about.profile.work_hours[d.id]!.start}–${about.profile.work_hours[d.id]!.end}`).join(", ") || "Not set"}</dd></div>
        <div><dt>{FIELD_LABEL.routine}</dt><dd>{ROUTINE.filter((a) => about.profile.routine[a.id]).map((a) => `${a.label} ${about.profile.routine[a.id]}`).join(", ") || "Not set"}</dd></div>
        <div><dt>{FIELD_LABEL.weekly_availability}</dt><dd>{about.profile.weekly_availability.mon !== undefined ? `${about.profile.weekly_availability.mon} min weekdays, ${about.profile.weekly_availability.sat ?? 0} min weekends` : "Not set"}</dd></div>
        <div><dt>{FIELD_LABEL.goals}</dt><dd>{about.profile.goals.join(" · ") || "None yet"}</dd></div>
        <div><dt>Style</dt><dd>{cap(about.profile.directness)}, {cap(about.profile.language)}</dd></div>
      </dl>
      {about.proposals.length > 0 && <p className="muted"><Link to="/inbox">{about.proposals.length} proposed change{about.proposals.length === 1 ? "" : "s"}</Link> waiting in your inbox.</p>}
    </section>}
  </section>;
}

/** Re-running the onboarding questions from Me. */
export function AboutMeRoute() {
  const { about, error, load } = useProfile();
  if (error) return <section className="page"><Notice notice={{ message: error.message, action: { label: "Retry", run: () => void load() } }} /></section>;
  if (!about) return <Loading />;
  return <Onboarding about={about} onDone={() => navigate("/me")} />;
}

const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
