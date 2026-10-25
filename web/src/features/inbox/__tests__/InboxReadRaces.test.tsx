// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InboxView, useInboxCount } from '../InboxView';
import { getProfile, listSuggestedActions, listWorkspaces, acceptProposal } from '../../../api/client';
import { listMemoryProposals, RECORDS_CHANGED } from '../../../api/memoryProposals';
vi.mock('../../../api/client', async original => ({ ...await original<typeof import('../../../api/client')>(), getProfile: vi.fn(), listSuggestedActions: vi.fn(), listWorkspaces: vi.fn(), acceptProposal: vi.fn() }));
vi.mock('../../../api/memoryProposals', async original => ({ ...await original<typeof import('../../../api/memoryProposals')>(), listMemoryProposals: vi.fn() }));
vi.mock('../../memory/MemoryProposals', () => ({ MemoryProposals: () => null }));
vi.mock('../PreparedCards', () => ({ PreparedCards: () => null }));
const proposal = { id: 'proposal-1', field: 'directness', value: 'gentle', reason: 'A suggested preference' };
const loaded = (items = [proposal]) => ({ profile: { revision: 'r1' }, proposals: items }) as unknown as Awaited<ReturnType<typeof getProfile>>;
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(r => { resolve = r; }); return { promise, resolve }; }
afterEach(() => { cleanup(); vi.resetAllMocks(); });
const setup = () => { vi.mocked(listSuggestedActions).mockResolvedValue([]); vi.mocked(listWorkspaces).mockResolvedValue([]); vi.mocked(listMemoryProposals).mockResolvedValue([]); };
it('does not resurrect a confirmed accepted proposal when an older refresh resolves later', async () => {
 setup(); const stale = deferred<Awaited<ReturnType<typeof getProfile>>>();
 vi.mocked(getProfile).mockResolvedValueOnce(loaded()).mockReturnValueOnce(stale.promise);
 vi.mocked(acceptProposal).mockResolvedValue({ profile: { revision: 'r2' } } as Awaited<ReturnType<typeof acceptProposal>>);
 render(<InboxView onChange={() => {}} />); await screen.findByRole('button', { name: 'Accept' });
 act(() => window.dispatchEvent(new Event(RECORDS_CHANGED))); await waitFor(() => expect(getProfile).toHaveBeenCalledTimes(2));
 fireEvent.click(screen.getByRole('button', { name: 'Accept' }));
 await waitFor(() => expect(screen.queryByText('A suggested preference')).toBeNull());
 await act(async () => { stale.resolve(loaded()); await stale.promise; });
 expect(screen.queryByText('A suggested preference')).toBeNull();
});
function Badge() { const inbox = useInboxCount(); return <span data-testid="count">{inbox.count}</span>; }
it('does not replace a fresh badge count with an older pending read', async () => {
 setup(); const older = deferred<Awaited<ReturnType<typeof getProfile>>>();
 vi.mocked(getProfile).mockReturnValueOnce(older.promise).mockResolvedValueOnce(loaded([]));
 render(<Badge />); await waitFor(() => expect(getProfile).toHaveBeenCalledTimes(1));
 act(() => window.dispatchEvent(new Event(RECORDS_CHANGED))); await waitFor(() => expect(getProfile).toHaveBeenCalledTimes(2));
 await act(async () => { older.resolve(loaded()); await older.promise; });
 expect(screen.getByTestId('count').textContent).toBe('0');
});
