import { request } from './client';
import type { Job } from './contracts';
export interface MaterialHit { source_id: string; revision: string; location_id: string; heading: string; text: string; score: number; kind: string; title: string; page: number | null }
export interface MeaningStatus { model: string | null; indexed: number; pending: number }
const enc = encodeURIComponent;
export const searchMaterial = (workspace: string, query: string, signal?: AbortSignal) => request<{ items: MaterialHit[] }>('GET', `/workspaces/${enc(workspace)}/search?q=${enc(query)}&limit=6`, undefined, signal).then(r => r.items);
export const getMeaningStatus = (signal?: AbortSignal) => request<MeaningStatus>('GET', '/search/meaning', undefined, signal);
export const importPublicUrl = (workspace: string, url: string, requestId: string, signal?: AbortSignal) => request<{ source_id: string; revision: string; name: string; changed: boolean }>('POST', `/workspaces/${enc(workspace)}/sources/url`, { url, request_id: requestId }, signal, { replay: false });
export interface GuideInput { prompt: string; note_id?: string; input_revision?: string; research: boolean; no_rush: boolean }
export const prepareGuide = (workspace: string, input: GuideInput, requestId: string, signal?: AbortSignal) => request<{ job: Job }>('POST', `/workspaces/${enc(workspace)}/study-guides`, { prompt: input.prompt, note_id: input.note_id, input_revision: input.input_revision, research: input.research, no_rush: input.no_rush, request_id: requestId }, signal, { replay: false }).then(r => r.job);
export const readGuideJob = (id: string, signal?: AbortSignal) => request<Job>('GET', `/jobs/${enc(id)}`, undefined, signal);
export const cancelGuideJob = (id: string, requestId: string, signal?: AbortSignal) => request<Job>('POST', `/jobs/${enc(id)}/cancel`, { request_id: requestId }, signal, { replay: false });
