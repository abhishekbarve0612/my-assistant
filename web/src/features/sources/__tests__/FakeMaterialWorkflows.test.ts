import { describe, expect, it } from 'vitest';
import { FakeServer } from '../../../api/fake';
const post = (fake: FakeServer, path: string, body: unknown) => fake.fetch(`/api/v1${path}`, { method: 'POST', headers: { 'X-Assistant-Request': '1' }, body: JSON.stringify(body) });
describe('material demo contracts', () => {
 it('searches only current material in the named workspace', async () => {
 const fake = new FakeServer(); const w = fake.addWorkspace('One'); const other = fake.addWorkspace('Two');
 const note = fake.addNote(w.id, 'study_guide', 'Trees', 'Rooted trees'); fake.addNote(other.id, 'my_note', 'Secret', 'Rooted elsewhere');
 const response = await fake.fetch(`/api/v1/workspaces/${w.id}/search?q=Rooted`); const body = await response.json();
 expect(body.items).toHaveLength(1); expect(body.items[0].source_id).toBe(note.id); expect(body.items[0].revision).toBe(note.revisions[0].id);
 });
 it('keeps demo guide job identity while honestly declining provider generation', async () => {
 const fake = new FakeServer(); const w = fake.addWorkspace('One'); const input = { prompt: 'Trees', research: false, no_rush: false, request_id: 'same' };
 const first = await (await post(fake, `/workspaces/${w.id}/study-guides`, input)).json();
 const second = await (await post(fake, `/workspaces/${w.id}/study-guides`, input)).json();
 expect(first.job.id).toBe(second.job.id); expect(first.job.state).toBe('failed'); expect(first.job.error.message).toContain('Demo'); expect(fake.jobs).toHaveLength(1);
 });
});
