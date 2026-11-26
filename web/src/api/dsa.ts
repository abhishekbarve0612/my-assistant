import { request } from "./client";
import type { DsaCodeReview, DsaHabit, DsaLogEntry, DsaOpenResult, DsaProblem, DsaProblemSummary, DsaRevisitData, DsaSession, DsaStart, DsaStarter } from "./dsaTypes";
export type * from "./dsaTypes";

const id = encodeURIComponent;
// DSA append operations have no replay receipt; even End's request_id is not replayed by the server.
const write = <T,>(path: string, body: unknown, signal?: AbortSignal) => request<T>("POST", path, body, signal, { replay: false });
export const openDsaProblem = (ref: string, signal?: AbortSignal) => write<DsaOpenResult>("/dsa/problems/open", { ref }, signal);
export const pasteDsaProblem = (body: { text: string; title?: string; number?: number; url?: string }, signal?: AbortSignal) => write<DsaProblem>("/dsa/problems/paste", body, signal);
export const memoryDsaProblem = (body: { title: string; number?: number }, signal?: AbortSignal) => write<DsaProblem>("/dsa/problems/memory", body, signal);
export const getDsaProblem = (problemId: string, signal?: AbortSignal) => request<DsaProblem>("GET", `/dsa/problems/${id(problemId)}`, undefined, signal);
export const listDsaProblems = async (signal?: AbortSignal) => (await request<{ items: DsaProblemSummary[] }>("GET", "/dsa/problems", undefined, signal)).items;
export const retryDsaBrief = (problemId: string, signal?: AbortSignal) => write<DsaProblem>(`/dsa/problems/${id(problemId)}/brief`, {}, signal);
export const startDsaSession = (body: DsaStart, signal?: AbortSignal) => write<DsaSession>("/dsa/sessions", body, signal);
export const getDsaSession = (sessionId: string, signal?: AbortSignal) => request<DsaSession>("GET", `/dsa/sessions/${id(sessionId)}`, undefined, signal);
export const getDsaThreadSession = (threadId: string, signal?: AbortSignal) => request<DsaSession>("GET", `/dsa/threads/${id(threadId)}/session`, undefined, signal);
export const writeDsaSession = (sessionId: string, action: "notes" | "code" | "step" | "end" | "recap", body: Record<string, unknown>, signal?: AbortSignal) => write<DsaSession>(`/dsa/sessions/${id(sessionId)}/${action}`, body, signal);
export const getDsaCodeReview = async (sessionId: string, signal?: AbortSignal) =>
  (await request<{ review: DsaCodeReview | null }>("GET", `/dsa/sessions/${id(sessionId)}/code-review`, undefined, signal)).review ?? null;
export const startDsaCodeReview = async (sessionId: string, code: string, requestId: string, signal?: AbortSignal) =>
  (await write<{ review: DsaCodeReview }>(`/dsa/sessions/${id(sessionId)}/code-review`, { code, request_id: requestId }, signal)).review;
export const revealDsaCodeReview = async (sessionId: string, reviewId: string, level: number, requestId: string, signal?: AbortSignal) =>
  (await write<{ review: DsaCodeReview }>(`/dsa/sessions/${id(sessionId)}/code-review/${id(reviewId)}/reveal`, { level, request_id: requestId }, signal)).review;
export const guessDsaCodeReview = async (sessionId: string, reviewId: string, answer: string, requestId: string, signal?: AbortSignal) =>
  (await write<{ review: DsaCodeReview }>(`/dsa/sessions/${id(sessionId)}/code-review/${id(reviewId)}/guess`, { answer, request_id: requestId }, signal)).review;
export const getDsaStarter = async (sessionId: string, signal?: AbortSignal) =>
  (await request<{ starter: DsaStarter | null }>("GET", `/dsa/sessions/${id(sessionId)}/starter-code`, undefined, signal)).starter ?? null;
export const startDsaStarter = async (sessionId: string, requestId: string, signal?: AbortSignal) =>
  (await write<{ starter: DsaStarter }>(`/dsa/sessions/${id(sessionId)}/starter-code`, { request_id: requestId }, signal)).starter;
export const reportDsaCase = (sessionId: string, caseId: string, body: { result: "failed" | "passed" | "not_tried"; actual?: string; request_id?: string }, signal?: AbortSignal) => write<DsaSession>(`/dsa/sessions/${id(sessionId)}/cases/${id(caseId)}`, body, signal);
export const listDsaLog = async (signal?: AbortSignal) => (await request<{ items: DsaLogEntry[] }>("GET", "/dsa/log?limit=200", undefined, signal)).items;
export const listDsaHabits = async (signal?: AbortSignal) => (await request<{ items: DsaHabit[] }>("GET", "/dsa/habits", undefined, signal)).items;
export const listDsaRevisits = async (signal?: AbortSignal) => (await request<{ items: DsaRevisitData[] }>("GET", "/dsa/revisits", undefined, signal)).items;
export const dismissDsaRevisit = (revisitId: string, signal?: AbortSignal) => write<{ dismissed: string }>(`/dsa/revisits/${id(revisitId)}/dismiss`, {}, signal);
