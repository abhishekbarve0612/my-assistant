import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, createWorkspace, getBookmark, newRequestId } from '../../api/client';
import type { Bookmark, Workspace } from '../../api/contracts';
import { Link, navigate, paths } from '../../router';
import { Button } from '../../ui/Button';
import { Dialog } from '../../ui/Dialog';
import { Field } from '../../ui/Form';
import { Icon } from '../../ui/Icon';
import { EmptyState, Loading, Notice, type NoticeState } from '../../ui/Notice';
import { RoomHeading } from '../../ui/RoomHeading';
import type { ShellData } from './WorkspaceShell';

function SubjectCard({ subject }: { subject: Workspace }) {
  const [bookmark, setBookmark] = useState<Bookmark | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let live = true; setBookmark(null); setFailed(false);
    getBookmark(subject.id).then(found => { if (live) setBookmark(found); }, () => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [subject.id, retry]);
  return <li className="subject-card">
    <Link to={paths.workspace(subject.id)} className="subject-card-link">
      <Icon name="learning" size={26} /><h2>{subject.title}</h2>
      <p>{bookmark?.next_step || 'Open your conversations, material and practice.'}</p>
      <span className="subject-card-action">{bookmark ? 'Continue' : 'Open subject'}<Icon name="arrow" size={18} /></span>
    </Link>
    {failed && <p className="subject-card-status">Next step unavailable. <Button onClick={() => setRetry(n => n + 1)}>Retry next step</Button></p>}
  </li>;
}
export function WorkspacesIndex({ data }: { data: ShellData }) {
  const [filter, setFilter] = useState(''), [limit, setLimit] = useState(20);
  const [creating, setCreating] = useState(false), [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState<NoticeState | null>(null);
  const [requestId, setRequestId] = useState(newRequestId);
  const submit = async (event: FormEvent) => {
    event.preventDefault(); if (!title.trim() || busy) return;
    setBusy(true); setNotice(null);
    try { const subject = await createWorkspace(title.trim(), requestId); data.addWorkspace(subject); setTitle(''); setRequestId(newRequestId()); setCreating(false); navigate(paths.workspace(subject.id)); }
    catch (error) { setNotice({ message: error instanceof ApiError ? error.message : "Couldn't create the subject. Try again." }); }
    finally { setBusy(false); }
  };
  const matching = (data.workspaces ?? []).filter(w => w.title.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase()));
  return <section className="page study-index">
    <RoomHeading room="study" title="Study" description="Pick a subject. Take one small step."><Button variant="primary" onClick={() => setCreating(true)}><Icon name="plus" size={18} />New subject</Button></RoomHeading>
    {data.workspacesError && <Notice notice={{ message: data.workspacesError, action: { label: 'Retry subjects', run: () => void data.reloadWorkspaces() } }} />}
    {data.workspaces === null && !data.workspacesError && <Loading label="Opening your subjects…" />}
    {data.workspaces?.length === 0 && <EmptyState title="What would you like to learn?">Start with one subject. Your questions can lead the way.</EmptyState>}
    {(data.workspaces?.length ?? 0) > 0 && <div className="subject-search"><Field label="Find a subject"><input type="search" value={filter} onChange={e => { setFilter(e.target.value); setLimit(20); }} placeholder="Search your subjects" /></Field>{filter && <Button onClick={() => { setFilter(''); setLimit(20); }}>Clear search</Button>}</div>}
    {!!matching.length && <ul className="subject-grid">{matching.slice(0, limit).map(subject => <SubjectCard key={subject.id} subject={subject} />)}</ul>}
    {!!data.workspaces?.length && !matching.length && <p role="status">No subjects match “{filter}”. Try another name.</p>}
    {matching.length > limit && <Button onClick={() => setLimit(n => n + 20)}>Show more subjects</Button>}
    {creating && <Dialog title="New subject" busy={busy} onClose={() => setCreating(false)}><form onSubmit={submit} noValidate className="settings-form"><Field label="Subject name"><input autoFocus maxLength={200} value={title} onChange={e => { setTitle(e.target.value); setRequestId(newRequestId()); }} placeholder="Like Distributed systems" disabled={busy} /></Field><Notice notice={notice} /><Button type="submit" variant="primary" busy={busy} disabled={!title.trim()}>Create subject</Button></form></Dialog>}
  </section>;
}
