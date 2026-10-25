// @vitest-environment jsdom

import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { afterEach, describe, it, expect, vi } from 'vitest';
import { searchMaterial } from '../../../api/materialWorkflows';
import { MaterialSearch } from '../MaterialSearch';
vi.mock('../../../api/materialWorkflows', () => ({ searchMaterial: vi.fn(async () => [{ source_id: 'n', revision: 'r7', location_id: 'l', kind: 'study_guide', title: 'Trees', heading: 'Roots', text: 'A rooted tree', page: null, score: 1 }]), getMeaningStatus: vi.fn(async () => ({ model: null, indexed: 0, pending: 0 })) }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });
describe('material search', () => { it('searches explicitly and opens the returned exact note revision', async () => {
 render(<MaterialSearch workspaceId="w" />);
 fireEvent.change(screen.getByLabelText('Search this workspace'), { target: { value: 'tree' } });
 fireEvent.click(screen.getByRole('button', { name: 'Search material' }));
 await waitFor(() => expect(screen.getByRole('link', { name: 'Trees' }).getAttribute('href')).toContain('revision=r7'));
 expect(screen.getByText('A rooted tree')).toBeTruthy();
 fireEvent.click(screen.getByRole('button', { name: 'Clear search' }));
 expect(screen.queryByText('A rooted tree')).toBeNull();
 });
 it('waits for deliberate submission after IME composition and ignores cleared late results', async () => {
 let resolve!: (v: Awaited<ReturnType<typeof searchMaterial>>) => void;
 vi.mocked(searchMaterial).mockImplementationOnce(() => new Promise(r => { resolve = r; }));
 render(<MaterialSearch workspaceId="ime" />); const input = screen.getByLabelText('Search this workspace');
 fireEvent.compositionStart(input); fireEvent.change(input, { target: { value: '木' } });
 fireEvent.submit(input.closest('form')!); expect(searchMaterial).not.toHaveBeenCalled();
 fireEvent.compositionEnd(input); fireEvent.submit(input.closest('form')!); expect(searchMaterial).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('button', { name: 'Clear search' }));
 resolve([{ source_id: 'old', revision: 'r', location_id: 'l', kind: 'my_note', title: 'Old result', heading: '', text: 'Stale text', score: 1, page: null }]);
 await waitFor(() => expect((input as HTMLInputElement).value).toBe('')); expect(screen.queryByText('Stale text')).toBeNull();
 }); });
