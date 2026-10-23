// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DataControlsSection } from '../OwnerControls';
import * as api from '../../../api/mentor';
vi.mock('../../../api/mentor');
afterEach(()=>{cleanup();vi.resetAllMocks();});
it('names the selected target and only deletes after app confirmation',async()=>{
  vi.mocked(api.deleteRecord).mockResolvedValue({});
  vi.mocked(api.deletionTargets).mockResolvedValue([{id:'reflection-123',title:'A calm day'}]);
  render(<DataControlsSection/>);
  const user=userEvent.setup();
  await user.selectOptions(screen.getByLabelText('Record type'),'reflection');
  await screen.findByRole('option',{name:'A calm day'});
  await user.selectOptions(screen.getByLabelText('Record to delete'),'reflection-123');
  await user.click(screen.getByRole('button',{name:'Review deletion'}));
  expect(api.deleteRecord).not.toHaveBeenCalled();
  const dialog=await screen.findByRole('dialog');
  expect(dialog.textContent).toContain('A calm day');
  await user.click(screen.getByRole('button',{name:'Delete permanently'}));
  expect(await screen.findByText('Record deleted.')).toBeTruthy();
  expect(api.deleteRecord).toHaveBeenCalledWith('reflection','reflection-123',expect.any(String));
});
it('keeps the target available after a failed deletion',async()=>{
  vi.mocked(api.deleteRecord).mockRejectedValue(new Error('No connection.'));
  vi.mocked(api.deletionTargets).mockResolvedValue([{id:'note-a',title:'My note'}]);
  render(<DataControlsSection/>);
  const user=userEvent.setup();
  await screen.findByRole('option',{name:'My note'});
  await user.selectOptions(screen.getByLabelText('Record to delete'),'note-a');
  await user.click(screen.getByRole('button',{name:'Review deletion'}));
  await user.click(screen.getByRole('button',{name:'Delete permanently'}));
  expect(await screen.findByText('No connection.')).toBeTruthy();
  expect((screen.getByLabelText('Record to delete') as HTMLSelectElement).value).toBe('note-a');
});
