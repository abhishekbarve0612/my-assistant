// @vitest-environment jsdom
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { StudyGuideForm } from '../StudyGuideForm';
import { ApiError } from '../../../api/errors';
import { prepareGuide, readGuideJob, cancelGuideJob } from '../../../api/materialWorkflows';
vi.mock('../../../api/materialWorkflows', () => ({ prepareGuide: vi.fn(), readGuideJob: vi.fn(), cancelGuideJob: vi.fn() }));
vi.mock('../../../api/client', () => ({ newRequestId: () => 'request-1', getNote: vi.fn(), listRecall: vi.fn(async () => []) }));
const job = { id: 'job-1', workspace_id: 'w', kind: 'prepare_study_guide', state: 'queued', attempts: 0, result: null, error: null, created_at: '', updated_at: '' } as const;
afterEach(() => { cleanup(); window.localStorage.clear(); vi.resetAllMocks(); });
describe('study guide recovery', () => {
 it('retains writing but permits correcting a confirmed refusal', async () => {
  vi.mocked(prepareGuide).mockRejectedValue(new ApiError({ code: 'invalid', message: 'Guide refused' }, 422));
  render(<StudyGuideForm workspaceId="w" noteId={null} onReady={() => {}} />);
  fireEvent.change(screen.getByLabelText('What should the guide explain?'), { target: { value: 'Trees' } }); fireEvent.click(screen.getByRole('button', { name: 'Request study guide' }));
  await screen.findByText('Guide refused');
  expect((screen.getByLabelText('What should the guide explain?') as HTMLTextAreaElement).disabled || screen.getByLabelText('What should the guide explain?').closest('fieldset')?.disabled).toBe(false);
 });
 it('recovers an unknown enqueue explicitly with the same identity, then only reads on remount', async () => {
  vi.mocked(prepareGuide).mockRejectedValueOnce(new Error('Connection lost')).mockResolvedValue(job);
  vi.mocked(readGuideJob).mockResolvedValue(job);
  const first = render(<StudyGuideForm workspaceId="recovery" noteId={null} onReady={() => {}} />);
  fireEvent.change(screen.getByLabelText('What should the guide explain?'), { target: { value: 'Trees' } }); fireEvent.click(screen.getByRole('button', { name: 'Request study guide' }));
  await screen.findByText('Connection lost'); expect(prepareGuide).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button', { name: 'Check original guide request' }));
  await screen.findByText('Job job-1'); expect(vi.mocked(prepareGuide).mock.calls[0][2]).toBe(vi.mocked(prepareGuide).mock.calls[1][2]);
  first.unmount(); render(<StudyGuideForm workspaceId="recovery" noteId={null} onReady={() => {}} />);
  await screen.findByText('Job job-1'); expect(prepareGuide).toHaveBeenCalledTimes(2);
  vi.mocked(cancelGuideJob).mockResolvedValue({ ...job, state: 'cancelled' });
  fireEvent.click(screen.getByRole('button', { name: 'Cancel guide generation' }));
  await waitFor(() => expect(screen.getByText('Guide: cancelled')).toBeTruthy());
 });
});
