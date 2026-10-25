// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { FakeServer } from '../../../api/fake';
import { EveningSummaryCard } from '../EveningSummaryCard';
import { WeeklyCheckIn } from '../../me/WeeklyCheckIn';
afterEach(() => {cleanup(); vi.unstubAllGlobals();});
it('reads a late evening note without replacing the structured record or regenerating', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch', fake.fetch);
 fake.eveningSummary = {local_date:'2026-10-24',dismissed:false,note:null,workspaces:[{workspace_id:'w1',workspace_title:'Study',done:[{id:'a1',title:'Read chapter',minutes:10}],moved:[],next:null}]};
 render(<EveningSummaryCard/>); await screen.findByText('Read chapter');
 fake.eveningSummary.note = 'A small step forward.';
 await userEvent.click(screen.getByRole('button',{name:'Refresh evening summary'}));
 await screen.findByText('A small step forward.'); expect(screen.getByText('Read chapter')).toBeTruthy();
 expect(fake.requests('POST','/companion')).toHaveLength(0);
});
it('refreshes a weekly note with GET and leaves proposals intact', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch',fake.fetch);
 render(<WeeklyCheckIn/>); await userEvent.click(screen.getByRole('button',{name:"Open this week's check-in"}));
 await screen.findByText(/Week of/);
 fake.learning.checkin!.note = 'Keep the next step small.';
 await userEvent.click(screen.getByRole('button',{name:'Refresh weekly check-in'}));
 await screen.findByText('Keep the next step small.');
 expect(fake.requests('POST','/weekly-checkins')).toHaveLength(1);
 expect(fake.requests('GET','/weekly-checkins/')).toHaveLength(1);
});
it('keeps the evening note and record visible when refresh fails', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch',fake.fetch);
 fake.eveningSummary = {local_date:'2026-10-24',dismissed:false,note:'Saved note',workspaces:[{workspace_id:'w',workspace_title:'Study',done:[{id:'a',title:'Saved action',minutes:10}],moved:[],next:null}]};
 render(<EveningSummaryCard/>); await screen.findByText('Saved note');
 fake.failNext('GET /companion/evening-summary',{status:503,code:'offline',message:'Try again later.'});
 await userEvent.click(screen.getByRole('button',{name:'Refresh evening summary'}));
 await screen.findByText('Try again later.'); expect(screen.getByText('Saved note')).toBeTruthy(); expect(screen.getByText('Saved action')).toBeTruthy();
});
it('shows an explicit retry when the initial evening summary read fails', async () => {
 const fake = new FakeServer(); vi.stubGlobal('fetch',fake.fetch);
 fake.eveningSummary = {local_date:'2026-10-24',dismissed:false,note:'Recovered note',workspaces:[{workspace_id:'w',workspace_title:'Study',done:[{id:'a',title:'Recovered action',minutes:10}],moved:[],next:null}]};
 fake.failNext('GET /companion/evening-summary',{status:503,code:'offline',message:'Evening summary unavailable.'});
 render(<EveningSummaryCard/>); await screen.findByText('Evening summary unavailable.');
 await userEvent.click(screen.getByRole('button',{name:'Retry evening summary'}));
 await screen.findByText('Recovered note'); expect(screen.getByText('Recovered action')).toBeTruthy();
 expect(fake.requests('POST','/companion')).toHaveLength(0);
});
it.each([false, true])('keeps a successfully read empty or dismissed evening summary quiet (dismissed=%s)', async (dismissed) => {
 const fake = new FakeServer(); vi.stubGlobal('fetch',fake.fetch);
 fake.eveningSummary = {local_date:'2026-10-24',dismissed,note:null,workspaces:[]};
 const view = render(<EveningSummaryCard/>);
 await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
 expect(view.container.textContent).toBe(''); expect(screen.queryByRole('alert')).toBeNull();
});
