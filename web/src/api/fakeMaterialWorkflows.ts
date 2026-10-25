/** Local demo records only: no page fetching, model generation or embeddings. */
import type { FakeServer } from './fake';
import type { Job } from './contracts';
import type { MaterialHit } from './materialWorkflows';
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } });
const error = (message: string, status = 404, code = 'not_found') => json({ code, message, retryable: false }, status);
export class FakeMaterialWorkflows {
 constructor(private server: FakeServer) {}
 route(method: string, path: string, query: URLSearchParams, body: Record<string, unknown> | null): Response | null {
  const server = this.server;
  if (path === '/search/meaning' && method === 'GET') return json({ model: null, indexed: 0, pending: 0 });
  const workspace = path.match(/^\/workspaces\/([^/]+)\/(search|sources\/url|study-guides)$/);
  if (workspace) {
   const id = decodeURIComponent(workspace[1]);
   if (!server.workspaces.some(w => w.id === id)) return error('That workspace was not found.');
   if (workspace[2] === 'search' && method === 'GET') {
    const q = query.get('q')?.trim().toLocaleLowerCase(); if (!q || q.length > 500) return error('Enter a search query up to 500 characters.', 422, 'invalid');
    const hits: MaterialHit[] = server.locations.filter(location => server.sources.some(s => s.id === location.source_id && s.workspace_id === id && s.revision === location.revision)).map(location => ({ ...location, score: 1 }));
    for (const node of server.nodes.filter(n => n.workspace_id === id && n.kind !== 'folder' && !n.trashed_at)) {
     const revision = node.revisions.at(-1); if (!revision) continue;
     const text = revision.content.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
     const locationId = `demo-${revision.id}`;
     hits.push({ source_id: node.id, revision: revision.id, location_id: locationId, kind: node.kind, title: node.title, heading: node.title, text, page: null, score: 1 });
     if (!server.locations.some(l => l.source_id === node.id && l.revision === revision.id && l.location_id === locationId)) server.locations.push({ kind: 'note', source_id: node.id, revision: revision.id, location_id: locationId, heading: node.title, title: node.title, text, page: null, current: true, href: `/library/notes/${node.id}#${locationId}` });
    }
    const limit = Math.min(20, Math.max(1, Number(query.get('limit')) || 6));
    return json({ items: hits.filter(hit => `${hit.title} ${hit.heading} ${hit.text}`.toLocaleLowerCase().includes(q)).slice(0, limit) });
   }
   if (workspace[2] === 'sources/url' && method === 'POST') {
    // The demo cannot fetch public pages: a named refusal preserves the owner's input.
    return error('Demo mode does not fetch public URLs. Upload or paste page text to try material search.', 422, 'demo_unavailable');
   }
   if (workspace[2] === 'study-guides' && method === 'POST') {
    const prompt = typeof body?.prompt === 'string' ? body.prompt.trim() : '';
    if (!prompt || prompt.length > 2000) return error('Describe the guide in 1–2000 characters.', 422, 'invalid');
    if (body?.note_id) {
     const note = server.nodes.find(n => n.id === body.note_id && n.workspace_id === id && n.kind === 'study_guide' && !n.trashed_at);
     if (!note) return error('That guide was not found.');
     if (note.revisions.at(-1)?.id !== body.input_revision) return error('The guide changed. Open its current revision before revising.', 409, 'stale_revision');
    }
    const payload = { workspace_id: id, prompt, note_id: body?.note_id ?? null, input_revision: body?.input_revision ?? null, research: body?.research === true, no_rush: body?.no_rush === true };
    return server.once(body, 'guide.prepare', payload, 202, () => {
     const job: Job = { id: server.nextId('guide-job'), workspace_id: id, kind: 'prepare_study_guide', state: 'failed', attempts: 0, result: null, error: { code: 'demo_unavailable', message: 'Demo mode does not generate study guides or run web research. Existing demo material remains available.' }, created_at: server.now(), updated_at: server.now() };
     server.jobs.push(job); return { job };
    });
   }
  }
  const cancel = path.match(/^\/jobs\/([^/]+)\/cancel$/);
  if (cancel && method === 'POST') {
   const job = server.jobs.find(j => j.id === decodeURIComponent(cancel[1])); if (!job) return error('That job was not found.');
   if (job.state === 'queued' || job.state === 'running') { job.state = 'cancelled'; job.updated_at = server.now(); }
   return json(job);
  }
  return null;
 }
}
