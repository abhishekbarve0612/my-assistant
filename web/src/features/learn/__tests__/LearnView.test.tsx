// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { LearnView } from '../LearnView';
import type { ShellData } from '../../workspaces/WorkspaceShell';
vi.mock('../../maps/MapPanel', () => ({ MapPanel: ({ workspaceId, focusTopic }: {workspaceId: string; focusTopic: string | null}) => <section aria-label="Learning map">{workspaceId}:{focusTopic ?? 'no topic'}</section> }));
vi.mock('../../../api/projectPractice', () => ({ listProjectSessions: vi.fn().mockResolvedValue({ items: [], active: null }) }));
afterEach(() => { cleanup(); vi.clearAllMocks(); window.history.replaceState(null, '', '/'); });
const data = { workspaces: [{id: 'java/work', title: 'Java'}, {id: 'sys', title: 'Systems'}], workspacesError: null, reloadWorkspaces: vi.fn(), providerMode: 'demo', addWorkspace: vi.fn() } as unknown as ShellData;
it('offers activities before asking for a subject and never starts work on selection', async () => {
  render(<LearnView data={data} />);
  expect(screen.queryByLabelText('Subject')).toBeNull();
  await userEvent.click(screen.getByRole('button', {name: /Mock interview/}));
  expect(screen.getByRole('dialog', {name: 'Mock interview'})).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText('Subject'), 'java/work');
  expect(screen.getByRole('link', {name: 'Open interview setup'}).getAttribute('href')).toBe('/interview?workspace=java%2Fwork');
});
it('uses a valid linked subject and preserves the map topic', async () => {
  window.history.replaceState(null, '', '/learn?workspace=sys&topic=topic-one');
  render(<LearnView data={data} />);
  expect(screen.getByRole('region', {name: 'Learning map'}).textContent).toBe('sys:topic-one');
  await userEvent.click(screen.getByRole('button', {name: /Workshop/}));
  expect(screen.getByRole('link', {name: 'Open workshops'}).getAttribute('href')).toBe('/workspaces/sys/workshops');
});
it('keeps activities available on failure and offers a manual retry after selection', async () => {
  const reload = vi.fn();
  render(<LearnView data={{...data, workspaces: null, workspacesError: 'Offline', reloadWorkspaces: reload}} />);
  await userEvent.click(screen.getByRole('button', {name: /DSA/}));
  expect(screen.getByRole('alert').textContent).toContain('Offline');
  expect(reload).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole('button', {name: 'Retry subjects'}));
  expect(reload).toHaveBeenCalledTimes(1);
});
it('removes the scoped destination if a subject disappears', async () => {
  const view = render(<LearnView data={{...data, workspaces: [data.workspaces![0]]}} />);
  await userEvent.click(screen.getByRole('button', {name: /Workshop/}));
  expect(screen.getByRole('link', {name: 'Open workshops'})).toBeTruthy();
  view.rerender(<LearnView data={{...data, workspaces: []}} />);
  expect(screen.queryByRole('link', {name: 'Open workshops'})).toBeNull();
  expect(screen.getByRole('link', {name: 'Create a subject'}).getAttribute('href')).toBe('/workspaces');
});
it('returns to the activity choices without starting an activity', async () => {
  render(<LearnView data={data} />);
  await userEvent.click(screen.getByRole('button', {name: /Scenario labs/}));
  await userEvent.click(screen.getByRole('button', {name: 'Back to activities'}));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByRole('button', {name: /Scenario labs/})).toBeTruthy();
});
