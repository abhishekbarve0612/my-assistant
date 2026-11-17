// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp, seedThread } from '../../../testing';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it('shows Study subject cards without blocking navigation on a failed bookmark', async () => {
  renderApp('/workspaces', {}, fake => {
    const w = fake.addWorkspace('Spring Core');
    fake.failNext(`GET /workspaces/${w.id}/bookmark`, { status: 503, message: 'Unavailable' });
  });
  await screen.findByRole('heading', { name: 'Study', level: 1 });
  expect((await screen.findByRole('link', { name: /Spring Core/ })).getAttribute('href')).toMatch(/^\/workspaces\//);
  expect(screen.getByRole('button', { name: 'New subject' })).toBeTruthy();
});
it('keeps unsent writing when options open, close, and enter Focus', async () => {
  const user = userEvent.setup();
  renderApp('/', {}, fake => { const {workspace, thread} = seedThread(fake); return `/workspaces/${workspace.id}/threads/${thread.id}`; });
  const box = await screen.findByLabelText('Message');
  await user.type(box, 'Keep my question');
  await user.click(screen.getByRole('button', { name: 'Conversation options' }));
  await screen.findByRole('dialog', { name: 'Conversation options' });
  expect(screen.getByLabelText('Reply as')).toBeTruthy();
  await user.keyboard('{Escape}');
  expect((box as HTMLTextAreaElement).value).toBe('Keep my question');
  await user.click(screen.getByRole('button', { name: 'Conversation options' }));
  await user.click(screen.getByRole('button', { name: 'Focus' }));
  expect(screen.queryByRole('dialog', { name: 'Conversation options' })).toBeNull();
  expect((box as HTMLTextAreaElement).value).toBe('Keep my question');
});
it('describes the letter-only unread badge independently of the combined Inbox total', async () => {
  renderApp('/write', {}, fake => {
    const base = fake.fetch;
    vi.spyOn(fake, 'fetch').mockImplementation((input, init) => String(input).endsWith('/letters/unread-count') ? Promise.resolve(Response.json({count:3})) : base(input,init));
  });
  await waitFor(() => expect(screen.getByRole('link',{name:'Write'}).getAttribute('aria-description')).toBe('3 new letters'));
  expect(screen.getByRole('link',{name:'Read letters'}).getAttribute('href')).toBe('/inbox#letters');
});
