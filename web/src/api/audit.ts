import { request } from './client';
export interface AuditScope { id: string; title: string; personal: boolean | number }
export interface AuditRun {
  id: string; state: 'queued'|'running'|'paused'|'completed'|'cancelled'; version: string;
  scope: AuditScope[]; rescan: boolean; cap_microusd: number; charged_microusd: number; actual_microusd: number|null;
  reason: string; total_units: number; done_units: number; total_turns: number;
  counts: {personal: number; app: number}; summary: string; created_at: string; read: boolean;
}
export interface AuditOverview { items: AuditRun[]; model_ready: boolean; paid: boolean; model: string|null; workspaces: AuditScope[] }
export const unreadAuditRuns=(items:AuditRun[])=>items.filter(run=>!run.read&&['completed','paused','cancelled'].includes(run.state));
export interface AuditFinding {
  id: string; bucket: 'personal'|'app'; kind: string; origin: string; title: string; requested: string; observed: string;
  instruction: string; scope: string; recovery: string; diagnosis: string; certainty: string;
  workspace_id: string; thread_id: string; personal_space: boolean; occurrences: number;
  preference_thread_id?: string|null;
  review_state: 'proposed'|'accepted'|'dismissed'|'resolved';
  new_evidence?: boolean;
  evidence: {message_id: string; quote: string; thread_id: string}[];
  diagnostic_facts?: {id: string; type: string; model?: string; outcome?: string; state?: string}[];
}
export interface AuditStart { workspace_ids?: string[]; cap_microusd?: number; rescan?: boolean }
const enc=encodeURIComponent;
const write=<T,>(path:string,body:object,signal?:AbortSignal)=>request<T>('POST',path,body,signal,{replay:false});
export const listAudits=(signal?:AbortSignal)=>request<AuditOverview>('GET','/audits',undefined,signal);
export const startAudit=(body:AuditStart,requestId:string,signal?:AbortSignal)=>write<AuditRun>('/audits',{...body,request_id:requestId},signal);
export const resumeAudit=(id:string,body:AuditStart,requestId:string,signal?:AbortSignal)=>write<AuditRun>(`/audits/${enc(id)}/resume`,{cap_microusd:body.cap_microusd,request_id:requestId},signal);
export const cancelAudit=(id:string,requestId:string,signal?:AbortSignal)=>write<AuditRun>(`/audits/${enc(id)}/cancel`,{request_id:requestId},signal);
export const readAudit=(id:string,requestId:string,signal?:AbortSignal)=>write<{id:string}>(`/audits/${enc(id)}/read`,{request_id:requestId},signal);
export const auditFindings=(id:string,workspaceId:string,signal?:AbortSignal)=>request<{items:AuditFinding[]}>('GET',`/audits/${enc(id)}/findings?workspace_id=${enc(workspaceId)}`,undefined,signal).then(r=>r.items);
export const reviewFinding=(id:string,state:AuditFinding['review_state'],requestId:string,signal?:AbortSignal)=>write<{id:string;state:string}>(`/audit-findings/${enc(id)}/review`,{state,request_id:requestId},signal);
