// @vitest-environment jsdom
import { cleanup, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { renderApp } from '../../../testing';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it('filters and reveals only already loaded workspaces', async () => {
 const { fake } = renderApp('/workspaces', {}, server => { for (let i = 0; i < 25; i++) server.addWorkspace(`Subject ${i}`); return '/workspaces'; });
 const input = await screen.findByLabelText('Find loaded workspaces'); const main = within(screen.getByRole('main'));
 expect(main.getAllByRole('link', { name: /^Subject/ })).toHaveLength(20);
 const reads = fake.log.filter(l => l.path === '/workspaces' && l.method === 'GET').length;
 await userEvent.setup().click(main.getByRole('button', { name: 'Show more loaded workspaces' }));
 expect(main.getAllByRole('link', { name: /^Subject/ })).toHaveLength(25);
 await userEvent.setup().type(input, 'Subject 24'); expect(main.getAllByRole('link', { name: /^Subject/ })).toHaveLength(1);
 expect(fake.log.filter(l => l.path === '/workspaces' && l.method === 'GET')).toHaveLength(reads);
});
it('retains selected thread and unsent message while filtering a bounded loaded list', async () => {
 let selected = '';
 const { fake } = renderApp('/', {}, server => { const w = server.addWorkspace('Threads'); const first = server.addThread(w.id, 'Old selected thread'); selected = first.id; for (let i = 0; i < 25; i++) server.addThread(w.id, `Recent ${i}`); return `/workspaces/${w.id}/threads/${selected}`; });
 const filter = await screen.findByLabelText('Find loaded threads'); const aside = within(screen.getByRole('complementary', { name: 'Threads' }));
 expect(aside.getByRole('link', { name: /Old selected thread/ }).getAttribute('aria-current')).toBe('page');
 expect(aside.getAllByRole('link')).toHaveLength(21);
 const composer = await screen.findByRole('textbox', { name: /message/i }); await userEvent.setup().type(composer, 'Keep this writing');
 const reads = fake.log.filter(l => l.path.endsWith('/threads') && l.method === 'GET').length;
 await userEvent.setup().type(filter, 'Recent 24');
 expect(aside.getAllByRole('link')).toHaveLength(2); expect(aside.getByRole('link', { name: /Old selected thread/ }).getAttribute('aria-current')).toBe('page');
 expect((composer as HTMLTextAreaElement).value).toBe('Keep this writing');
 expect(fake.log.filter(l => l.path.endsWith('/threads') && l.method === 'GET')).toHaveLength(reads);
});
