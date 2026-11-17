import { useEffect, useState } from "react";
import { dismissRecap, getBookmark, getLatestRecap } from "../../api/client";
import type { Bookmark, SessionRecap, Workspace } from "../../api/contracts";
import { Link, paths } from "../../router";
import { useAppearance } from "../../theme/appearance";
import { Icon, type IconName } from "../../ui/Icon";
import { AskBox } from "./AskBox";

import { CompanionFace } from "../../ui/CompanionFace";

type Resume = { workspace: Workspace; bookmark: Bookmark | null };

/** The newest resume point across workspaces, or the most recent workspace when none has one yet. */
function useResume(workspaces: Workspace[] | null, refreshKey: number): Resume | null | undefined {
  const [resume, setResume] = useState<Resume | null | undefined>(undefined);
  useEffect(() => {
    if (!workspaces) return;
    if (workspaces.length === 0) { setResume(null); return; }
    let live = true;
    Promise.allSettled(workspaces.map((w) => getBookmark(w.id))).then((found) => {
      if (!live) return;
      const marks = found.flatMap((result, i) => result.status === "fulfilled" && result.value ? [{ workspace: workspaces[i], bookmark: result.value }] : []);
      marks.sort((a, b) => b.bookmark.created_at.localeCompare(a.bookmark.created_at));
      setResume(marks[0] ?? { workspace: workspaces[workspaces.length - 1], bookmark: null });
    });
    return () => { live = false; };
  }, [workspaces, refreshKey]);
  return resume;
}

function greeting(now: Date | null, timezone: string | null) {
  let hour = (now ?? new Date()).getHours();
  try { if (now && timezone) hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: timezone }).format(now)); }
  catch { /* Fall back to this device's clock. */ }
  return hour < 5 ? "Still up" : hour < 12 ? "Morning" : hour < 17 ? "Afternoon" : "Evening";
}

const TILES: { to: string; room: string; title: string; line: string; icon: IconName }[] = [
  { to: "/workspaces", room: "study", title: "Study", line: "Tutor, quizzes and mock interviews", icon: "learning" },
  { to: "/write", room: "write", title: "Write", line: "Think out loud and get a letter back", icon: "pen" },
  { to: "/notebooks", room: "notes", title: "Notebook", line: "Your notes and recall cards", icon: "notebook" },
  { to: "/learn", room: "practice", title: "Practice", line: "Interviews, DSA, projects and labs", icon: "target" },
];

/** The top of Today: one clear next step, a place to ask, and the rooms. Its shape follows the chosen style. */
export function TodayHero({ workspaces, now, timezone, refreshKey }: { workspaces: Workspace[] | null; now: Date | null; timezone: string | null; refreshKey: number }) {
  const { style } = useAppearance();
  const resume = useResume(workspaces, refreshKey);
  const hello = greeting(now, timezone);
  const next = resume ? <ContinueCard resume={resume} variant={style} /> : resume === null ? <StartCard variant={style} /> : <div className="hero-continue hero-continue-loading" aria-hidden="true" />;

  if (style === "companion") return <section className="today-hero today-hero-companion" aria-label="Start here">
    <CompanionFace />
    <p className="hero-greeting">{hello}. {resume?.bookmark ? "Want to pick up where we stopped, or just talk?" : "What would you like to do?"}</p>
    <div className="hero-choices">
      {resume && <Link className="hero-choice hero-choice-main" to={paths.workspace(resume.workspace.id)}>Continue {resume.workspace.title}</Link>}
      <Link className="hero-choice" to="/chat">Just talk</Link>
      <Link className="hero-choice" to="/write">Write it down</Link>
    </div>
    {resume?.bookmark && <p className="hero-hint">Next: {resume.bookmark.next_step}</p>}
    <LastSession refreshKey={refreshKey} />
    <AskBox workspaces={workspaces} placeholder="Or say anything…" />
  </section>;

  if (style === "desk") return <section className="today-hero today-hero-desk" aria-label="Start here">
    <p className="hero-greeting">{hello}. Pick any card.</p>
    <div className="desk-cards">
      {next}
      <Link className="desk-card desk-sticky" to="/notebooks"><span className="desk-card-title">Notebook</span><span>Keep writing, or flip your recall cards.</span></Link>
      <Link className="desk-card desk-envelope" to="/write"><Icon name="inbox" size={28} /><span className="desk-card-title">Write</span><span>Get it off your mind. A letter comes back.</span></Link>
      <Link className="desk-card desk-tab" to="/learn"><span className="desk-card-title">Practice</span><span>Interviews, DSA, projects</span></Link>
    </div>
    <LastSession refreshKey={refreshKey} />
    <AskBox workspaces={workspaces} placeholder="Scribble a question, a thought, a link…" />
  </section>;

  return <section className="today-hero today-hero-rooms" aria-label="Start here">
    <p className="hero-greeting">{hello}, ready for one small round?</p>
    <div className="hero-top">
      {next}
      <AskBox workspaces={workspaces} placeholder="Ask anything, or just think out loud…" />
    </div>
    <LastSession refreshKey={refreshKey} />
    <ul className="room-tiles">{TILES.map((tile) => <li key={tile.to}>
      <Link className={`room-tile room-link room-${tile.room}`} to={tile.to}>
        <span className="room-icon"><Icon name={tile.icon} /></span>
        <span className="room-tile-title">{tile.title}</span>
        <span className="room-tile-line">{tile.line}</span>
      </Link>
    </li>)}</ul>
  </section>;
}

function ContinueCard({ resume, variant }: { resume: Resume; variant: string }) {
  const { workspace, bookmark } = resume;
  return <article className={`hero-continue hero-continue-${variant}`} aria-label={`Continue ${workspace.title}`}>
    <p className="hero-kicker">{bookmark ? "Pick up where you left off" : "Your latest subject"}</p>
    <h2 className="hero-title">{bookmark?.next_step ?? workspace.title}</h2>
    <p className="hero-body">{bookmark?.difficulty ? `Last time, the hard part was ${bookmark.difficulty.charAt(0).toLowerCase()}${bookmark.difficulty.slice(1)}.` : "Open it and ask your next question. I'll keep track from there."}</p>
    <Link className="hero-go" to={paths.workspace(workspace.id)}>Continue</Link>
  </article>;
}

/** The newest session recap, until it is put away. Says nothing when there isn't one. */
function LastSession({ refreshKey }: { refreshKey: number }) {
  const [recap, setRecap] = useState<SessionRecap | null>(null);
  useEffect(() => {
    let live = true;
    getLatestRecap().then((found) => { if (live) setRecap(found); }, () => undefined);
    return () => { live = false; };
  }, [refreshKey]);
  if (!recap) return null;
  const putAway = () => { setRecap(null); void dismissRecap(recap.id).catch(() => undefined); };
  return <aside className="last-session" aria-label="Last session">
    <p className="last-session-kicker">Last session · {recap.subject}</p>
    <p className="last-session-line">{recap.headline}</p>
    {recap.next_step && <p className="last-session-next">Next time: {recap.next_step}</p>}
    <button type="button" className="last-session-close" onClick={putAway} aria-label="Put the recap away"><Icon name="close" size={16} /></button>
  </aside>;
}

function StartCard({ variant }: { variant: string }) {
  return <article className={`hero-continue hero-continue-${variant}`} aria-label="Start studying">
    <p className="hero-kicker">A fresh start</p>
    <h2 className="hero-title">Pick something you want to learn</h2>
    <p className="hero-body">Make a study space for it, then ask your first question.</p>
    <Link className="hero-go" to="/workspaces">Start</Link>
  </article>;
}

export { CompanionFace } from "../../ui/CompanionFace";
