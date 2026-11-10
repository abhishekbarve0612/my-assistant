// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from '../../../testing';
import { useInboxCount } from '../../inbox/InboxView';
import type { AuditRun } from '../../../api/audit';

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const run:AuditRun={id:'audit-notice',state:'completed',version:'v1',scope:[],rescan:false,cap_microusd:0,charged_microusd:0,actual_microusd:0,reason:'',total_units:0,done_units:0,total_turns:0,counts:{personal:0,app:0},summary:'Nothing new to review.',created_at:'2026-11-09T00:00:00Z',read:false};

it('counts an unread audit and clears the empty message until it is marked read',async()=>{
  const user=userEvent.setup();
  const {fake}=renderApp('/inbox',{},f=>{f.auditRuns.push({...run});});
  const {result}=renderHook(()=>useInboxCount());
  await screen.findByText('Audit result available');
  await waitFor(()=>expect(result.current.count).toBe(1));
  expect(screen.queryByRole('heading',{name:'Nothing waiting'})).toBeNull();
  await user.click(screen.getByRole('button',{name:'Mark audit read'}));
  await waitFor(()=>expect(result.current.count).toBe(0));
  expect(await screen.findByRole('heading',{name:'Nothing waiting'})).toBeTruthy();
  expect(fake.auditRuns[0].read).toBe(true);
});

it('keeps the normal Inbox count when audit summaries cannot load',async()=>{
  renderApp('/inbox',{},fake=>{
    fake.proposals.push({id:'proposal',field:'goals',value:['Learn queues'],reason:'Asked explicitly',origin_message_id:null,created_at:'2026-11-09T00:00:00Z'});
    fake.failNext('GET /audits',{status:500});
  });
  const {result}=renderHook(()=>useInboxCount());
  await waitFor(()=>expect(result.current.count).toBe(1));
});
