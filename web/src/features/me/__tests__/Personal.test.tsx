// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PersonalControls } from '../PersonalControls';
import * as mentor from '../../../api/mentor';
vi.mock('../../../api/mentor');
afterEach(()=>{cleanup();vi.resetAllMocks();localStorage.clear();});
it('retains a failed reflection and requires acceptance before completion',async()=>{
  vi.mocked(mentor.personalGoals).mockResolvedValue([]);
  vi.mocked(mentor.practices).mockResolvedValue([]);
  vi.mocked(mentor.routineItems).mockResolvedValue([]);
  vi.mocked(mentor.reflections).mockResolvedValue([]);
  vi.mocked(mentor.suggestions).mockResolvedValue([{id:'s',goal_id:'g',text:'Walk outside',minutes:5,smaller_version:'Stand outside',kind:'practice',state:'suggested',action_id:null}]);
  vi.mocked(mentor.addReflection).mockRejectedValue(new Error('Offline. Try again.'));
  vi.mocked(mentor.decideSuggestion).mockResolvedValue({id:'s',goal_id:'g',text:'Walk outside',minutes:5,smaller_version:'Stand outside',kind:'practice',state:'accepted',action_id:'a'});
  render(<PersonalControls workspaceId="personal"/>);
  await screen.findByText('Walk outside');
  expect(screen.queryByRole('button',{name:'Done'})).toBeNull();
  const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:'Accept'}));
  expect(await screen.findByRole('button',{name:'Done'})).toBeTruthy();
  await user.type(screen.getByLabelText('Reflection'),'A calm day.');
  await user.click(screen.getByRole('button',{name:'Save reflection'}));
  expect(await screen.findByText('Offline. Try again.')).toBeTruthy();
  expect((screen.getByLabelText('Reflection') as HTMLTextAreaElement).value).toBe('A calm day.');
});
