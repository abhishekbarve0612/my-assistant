import { useState } from 'react';
import { Link, paths, useSearch } from '../../router';
import { Field } from '../../ui/Form';
import { Loading, Notice } from '../../ui/Notice';
import { Button } from '../../ui/Button';
import { Dialog } from '../../ui/Dialog';
import { Icon, type IconName } from '../../ui/Icon';
import { RoomHeading } from '../../ui/RoomHeading';
import { MapPanel } from '../maps/MapPanel';
import { ActiveProjectSession } from '../projects/ActiveProjectSession';
import type { ShellData } from '../workspaces/WorkspaceShell';
const ACTIVITIES: {id: string; icon: IconName; title: string; description: string; action: string}[] = [
  {id:'interview',icon:'thread',title:'Mock interview',description:'Find your words. Try an interview with room to learn.',action:'Open interview setup'},
  {id:'dsa',icon:'algorithm',title:'DSA',description:'Untangle a problem, one idea at a time.',action:'Open DSA setup'},
  {id:'project',icon:'project',title:'Project task',description:'Put an idea to work in a real practice codebase.',action:'Explore project tasks'},
  {id:'lab',icon:'settings',title:'Scenario labs',description:'Make a prediction. Change something. See what happens.',action:'Open scenario labs'},
  {id:'workshop',icon:'library',title:'Workshop',description:'Work through guided steps and try things for yourself.',action:'Open workshops'},
];
/** Choosing an activity only prepares navigation; its own setup explicitly starts work. */
export function LearnView({ data }: { data: ShellData }) {
  const linked = new URLSearchParams(useSearch());
  const [chosen, setChosen] = useState<string | null>(null);
  const [activity, setActivity] = useState<typeof ACTIVITIES[number] | null>(null);
  const candidate = chosen ?? linked.get('workspace') ?? (data.workspaces?.length === 1 ? data.workspaces[0].id : '');
  const workspace = data.workspaces?.find(w => w.id === candidate);
  const query = workspace ? new URLSearchParams({workspace: workspace.id}).toString() : '';
  const destinations: Record<string,string> = workspace ? { interview:`${paths.interview}?${query}`,dsa:paths.dsaSetup(workspace.id),project:`/projects?${query}`,lab:paths.lab(workspace.id,''),workshop:paths.view(workspace.id,'workshops') } : {};
  return <section className="page learning-page practice-room">
    <RoomHeading room="practice" title="Practice" description="Pick a way to try. A small round is enough." />
    <ActiveProjectSession hideWhenEmpty />
    <div className="practice-choices" aria-label="Practice activities">{ACTIVITIES.map(item => <button key={item.id} type="button" className="practice-choice" data-activity={item.id} onClick={() => setActivity(item)}><span className="practice-choice-art" aria-hidden="true"><Icon name={item.icon} size={32} /></span><span className="practice-choice-title">{item.title}</span><span className="practice-choice-description">{item.description}</span><Icon name="arrow" size={18} /></button>)}</div>
    {workspace && <details className="practice-map" open={!!linked.get('topic')}><summary>Your learning map · {workspace.title}</summary><MapPanel key={workspace.id} workspaceId={workspace.id} focusTopic={linked.get('workspace') === workspace.id ? linked.get('topic') : null} /></details>}
    {activity && <Dialog dismissOnBackdrop className="activity-setup-dialog" title={activity.title} onClose={() => setActivity(null)}>
      <p>Which subject would you like to practise?</p>
      <Notice notice={data.workspacesError ? {message:data.workspacesError,action:{label:'Retry subjects',run:() => void data.reloadWorkspaces()}} : null} />
      {data.workspaces === null && !data.workspacesError && <Loading label="Opening subjects…" />}
      {!!data.workspaces?.length && <Field label="Subject"><select value={workspace?.id ?? ''} onChange={e => setChosen(e.target.value)}><option value="">Choose a subject</option>{data.workspaces.map(w => <option value={w.id} key={w.id}>{w.title}</option>)}</select></Field>}
      {data.workspaces?.length === 0 && <p><Link to="/workspaces">Create a subject</Link> to keep your practice together.</p>}
      <div className="form-actions"><Button onClick={() => setActivity(null)}>Back to activities</Button>{workspace && <Link className="button button-primary" to={destinations[activity.id]}>{activity.action}</Link>}</div>
    </Dialog>}
  </section>;
}
