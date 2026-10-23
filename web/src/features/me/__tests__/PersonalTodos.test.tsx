// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PersonalTodos } from '../PersonalTodos';
import * as api from '../../../api/mentor';
import * as activity from '../../../api/activity';
import { getSettings } from '../../../api/client';
vi.mock('../../../api/mentor');vi.mock('../../../api/activity');
vi.mock('../../../api/client',async original=>({...await original<typeof import('../../../api/client')>(),getSettings:vi.fn()}));
afterEach(()=>{cleanup();vi.resetAllMocks();});
it('keeps a failed personal to-do and uses configured zone wall time',async()=>{
 vi.mocked(activity.activityActions).mockResolvedValue([]);
 vi.mocked(getSettings).mockResolvedValue({timezone:'Asia/Kolkata',directness:'direct',detail:'brief',initiative:'within_goals',language:'english'});
 vi.mocked(api.addPersonalTodo).mockRejectedValue(new Error('Offline.'));
 render(<PersonalTodos workspaceId="personal"/>);
 await screen.findByText(/Asia\/Kolkata/);
 const user=userEvent.setup();await user.type(screen.getByLabelText('Personal to-do'),'Walk outside');
 await user.type(screen.getByLabelText('Due time (optional)'),'2026-10-22T18:00');
 await user.click(screen.getByRole('button',{name:'Add personal to-do'}));
 expect(await screen.findByText('Offline.')).toBeTruthy();
 expect((screen.getByLabelText('Personal to-do') as HTMLInputElement).value).toBe('Walk outside');
 expect(api.addPersonalTodo).toHaveBeenCalledWith('Walk outside','2026-10-22T18:00',expect.any(String));
});
