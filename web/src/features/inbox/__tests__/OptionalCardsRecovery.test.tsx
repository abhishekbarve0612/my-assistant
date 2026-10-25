// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { FakeServer } from '../../../api/fake';
import { PreparedCards } from '../PreparedCards';
import { ReturnBrief } from '../../workspaces/ReturnBrief';
afterEach(() => {cleanup(); vi.unstubAllGlobals();});
it('shows a failed preparations read and recovers explicitly', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch', fake.fetch);
 fake.focus.addPrepared('w1',{result:{title:'Useful reading'}});
 fake.failNext('GET /preparations',{status:503,code:'offline',message:'Preparations unavailable.'});
 render(<PreparedCards workspaceId="w1"/>);
 await screen.findByText('Preparations unavailable.');
 await userEvent.click(screen.getByRole('button',{name:'Retry prepared items'}));
 await screen.findByText('Useful reading');
});
it('keeps an item visible when dismissal fails and offers explicit retry', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch', fake.fetch);
 const item = fake.focus.addPrepared('w1',{result:{title:'Useful reading'}});
 render(<PreparedCards workspaceId="w1"/>); await screen.findByText('Useful reading');
 fake.failNext(`POST /preparations/${item.id}/dismiss`,{status:503,code:'offline',message:'Dismissal unavailable.'});
 await userEvent.click(screen.getByRole('button',{name:'Dismiss'}));
 await screen.findByText('Dismissal unavailable.'); expect(screen.getByText('Useful reading')).toBeTruthy();
 await userEvent.click(screen.getByRole('button',{name:'Retry dismissal'}));
 await screen.findByText('Prepared item dismissed.'); expect(screen.queryByText('Useful reading')).toBeNull();
});
it('shows a failed return brief read and recovers without changing workspace content', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch', fake.fetch);
 fake.focus.returnBriefs.set('w1',{workspace_id:'w1',away_days:2,last_active_at:'2026-10-23',next_step:'Read the next chapter',intentions:[],parked:[],parked_count:0,recall_due:0,upcoming:[],prepared:[]});
 fake.failNext('GET /workspaces/w1/return-brief',{status:503,code:'offline',message:'Brief unavailable.'});
 render(<ReturnBrief workspaceId="w1"/>); await screen.findByText('Brief unavailable.');
 await userEvent.click(screen.getByRole('button',{name:'Retry return brief'}));
 await screen.findByText('Where you left off: Read the next chapter');
});
it('keeps the last prepared content on a failed refresh', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch', fake.fetch);
 fake.focus.addPrepared('w1',{result:{title:'Useful reading'}});
 render(<PreparedCards workspaceId="w1"/>); await screen.findByText('Useful reading');
 fake.failNext('GET /preparations',{status:503,code:'offline',message:'Refresh unavailable.'});
 await userEvent.click(screen.getByRole('button',{name:'Refresh prepared items'}));
 await screen.findByText('Refresh unavailable.'); expect(screen.getByText('Useful reading')).toBeTruthy();
 expect(screen.getByText('Showing the last loaded prepared items.')).toBeTruthy();
});
it('keeps the last return brief on a failed refresh and scopes closure to its workspace', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch',fake.fetch);
 const brief = {workspace_id:'w1',away_days:2,last_active_at:'2026-10-23',next_step:'Read the next chapter',intentions:[],parked:[],parked_count:0,recall_due:0,upcoming:[],prepared:[]};
 fake.focus.returnBriefs.set('w1',brief); fake.focus.returnBriefs.set('w2',{...brief,workspace_id:'w2',next_step:'Start another subject'});
 const view = render(<ReturnBrief workspaceId="w1"/>); await screen.findByText('Where you left off: Read the next chapter');
 fake.failNext('GET /workspaces/w1/return-brief',{status:503,code:'offline',message:'Refresh unavailable.'});
 await userEvent.click(screen.getByRole('button',{name:'Refresh return brief'})); await screen.findByText('Refresh unavailable.');
 expect(screen.getByText('Where you left off: Read the next chapter')).toBeTruthy();
 await userEvent.click(screen.getByRole('button',{name:'Close'}));
 view.rerender(<ReturnBrief workspaceId="w2"/>); await screen.findByText('Where you left off: Start another subject');
 expect(screen.queryByText('Where you left off: Read the next chapter')).toBeNull();
});
