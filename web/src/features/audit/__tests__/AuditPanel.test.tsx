// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import * as api from '../../../api/audit';
import { AuditPanel } from '../AuditPanel';
vi.mock('../../../api/audit');
afterEach(() => { cleanup(); localStorage.clear(); vi.restoreAllMocks(); });
const run: api.AuditRun = { id:'run-1',state:'completed',version:'v1',scope:[{id:'w1',title:'Coding',personal:false}],rescan:false,cap_microusd:0,charged_microusd:0,actual_microusd:0,reason:'',total_units:1,done_units:1,total_turns:1,counts:{personal:1,app:1},summary:'Reviewed 1 of 1 batches.',created_at:'2026-11-08T12:00:00Z',read:false };
const overview: api.AuditOverview = { items:[],model_ready:true,paid:false,model:'local',workspaces:run.scope };
beforeEach(() => { vi.clearAllMocks(); vi.mocked(api.listAudits).mockResolvedValue(overview); vi.mocked(api.auditFindings).mockResolvedValue([]); vi.mocked(api.startAudit).mockResolvedValue(run); });

it('runs only on request and keeps audit spending explicit',async () => {
  const user=userEvent.setup();
  render(<AuditPanel />);
  await screen.findByRole('button',{name:'Run audit'});
  expect(api.startAudit).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button',{name:'Run audit'}));
  await waitFor(() => expect(api.startAudit).toHaveBeenCalledTimes(1));
  expect(vi.mocked(api.startAudit).mock.calls[0][0]).toMatchObject({rescan:false});
});

it('loads scoped results and copying an instruction never applies it',async () => {
  const user=userEvent.setup();
  vi.mocked(api.listAudits).mockResolvedValue({...overview,items:[run]});
  vi.mocked(api.auditFindings).mockResolvedValue([{id:'finding-1',bucket:'personal',kind:'preference',origin:'user_statement',title:'Hints first',requested:'Hints before solutions',observed:'Solutions given',instruction:'Give hints first.',scope:'workspace',recovery:'unresolved',diagnosis:'Cause unknown.',certainty:'unknown',workspace_id:'w1',thread_id:'thread-1',personal_space:false,occurrences:2,review_state:'proposed',evidence:[{message_id:'m1',quote:'hints first',thread_id:'thread-1'}]}]);
  render(<AuditPanel />);
  expect(await screen.findByText('Hints first')).toBeTruthy();
  expect(api.auditFindings).toHaveBeenCalledWith('run-1','w1',expect.anything());
  await user.click(screen.getByRole('button',{name:'Copy instruction'}));
  expect(await screen.findByText(/Instruction copied/)).toBeTruthy();
  expect(api.reviewFinding).not.toHaveBeenCalled();
  expect(screen.getByRole('link',{name:'Open workspace preferences'}).getAttribute('href')).toContain('thread-1');
  expect(within(screen.getByRole('region',{name:'Personal instructions'})).getByLabelText('Suggested instruction')).toHaveProperty('value','Give hints first.');
});

it('retains a request identity after an ambiguous start and retries that request',async () => {
  const user=userEvent.setup();
  vi.mocked(api.startAudit).mockRejectedValueOnce(new Error('Network interrupted')).mockResolvedValueOnce(run);
  render(<AuditPanel />);
  await user.click(await screen.findByRole('button',{name:'Run audit'}));
  await user.click(await screen.findByRole('button',{name:'Retry same request'}));
  await waitFor(() => expect(api.startAudit).toHaveBeenCalledTimes(2));
  expect(vi.mocked(api.startAudit).mock.calls[0][1]).toBe(vi.mocked(api.startAudit).mock.calls[1][1]);
});

it('requires a positive allowance for a paid audit',async () => {
  const user=userEvent.setup();
  vi.mocked(api.listAudits).mockResolvedValue({...overview,paid:true});
  render(<AuditPanel />);
  await user.click(await screen.findByRole('button',{name:'Run audit'}));
  expect(await screen.findByText(/Enter a positive USD allowance/)).toBeTruthy();
  expect(api.startAudit).not.toHaveBeenCalled();
});

it('refreshes feedback even when a completed run has unchanged progress',async()=>{
  const user=userEvent.setup();
  vi.mocked(api.listAudits).mockResolvedValue({...overview,items:[run]});
  render(<AuditPanel/>);
  await waitFor(()=>expect(api.auditFindings).toHaveBeenCalledTimes(1));
  await user.click(screen.getByRole('button',{name:'Refresh audit status'}));
  await waitFor(()=>expect(api.auditFindings).toHaveBeenCalledTimes(2));
});

it('keeps dismissed suggestions hidden until requested',async()=>{
  const user=userEvent.setup();
  vi.mocked(api.listAudits).mockResolvedValue({...overview,items:[run]});
  vi.mocked(api.auditFindings).mockResolvedValue([{id:'dismissed',bucket:'app',kind:'feature_request',origin:'user_statement',title:'Previously dismissed feature',requested:'Add a comparison',observed:'Unavailable',instruction:'',scope:'workspace',recovery:'unknown',diagnosis:'Unknown',certainty:'unknown',workspace_id:'w1',thread_id:'t1',personal_space:false,occurrences:1,review_state:'dismissed',new_evidence:false,evidence:[]}]);
  render(<AuditPanel/>);
  await screen.findByLabelText('Show dismissed suggestions');
  expect(screen.queryByText('Previously dismissed feature')).toBeNull();
  await user.click(screen.getByLabelText('Show dismissed suggestions'));
  expect(await screen.findByText('Previously dismissed feature')).toBeTruthy();
});

it('shows meaningful progress and identifies the next-run model',async()=>{
  vi.mocked(api.listAudits).mockResolvedValue({...overview,items:[{...run,state:'running',total_units:4,done_units:1}]});
  render(<AuditPanel/>);
  expect(await screen.findByRole('heading',{name:'Audit in progress'})).toBeTruthy();
  expect(screen.getByRole('progressbar',{name:'Reviewed batches'})).toHaveProperty('value',1);
  expect(screen.getByRole('progressbar',{name:'Reviewed batches'})).toHaveProperty('max',4);
  expect(screen.getByText(/Next run uses local/)).toBeTruthy();
});
