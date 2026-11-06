import { addSource, newRequestId, request } from "./client";
import type { IngestionResult, Job } from "./contracts";
import { importPublicUrl } from "./materialWorkflows";

export interface NotesPreparationInput { source_ids: string[]; prompt: string; research: boolean }
export interface ArticleInput {
  preparation_id: string; approach_id: string; answers: Record<string, string>;
  instructions: string; length: "short" | "standard" | "deep";
}
export interface NotesBrief {
  title: string; summary: string; prerequisites: string[]; gaps: string[];
  approaches: { id: string; label: string; reason: string; outline: string[] }[];
  recommended_approach: string;
  questions: { id: string; question: string; reason: string; recommendation: string; options: string[] }[];
}
export interface NotesPreparation {
  brief: NotesBrief; source_ids: string[]; source_revisions: Record<string, string>;
  sources: { id: string; title: string }[];
  research: NotesResearch;
  inspected_characters: number; available_characters: number; unread_chunks: number;
  made_by: "model" | "fallback";
}
export interface NotesResearch {
  saved: { source_id: string; name: string; url: string }[];
  failed: { url: string; message: string }[]; engine: string | null;
}
const enc = encodeURIComponent;
export const prepareNotes = (workspace: string, input: NotesPreparationInput, requestId: string, signal?: AbortSignal) =>
  request<{ job: Job }>("POST", `/workspaces/${enc(workspace)}/notes/prepare`, { ...input, request_id: requestId }, signal, { replay: false }).then(r => r.job);
export const generateArticle = (workspace: string, input: ArticleInput, requestId: string, signal?: AbortSignal) =>
  request<{ job: Job }>("POST", `/workspaces/${enc(workspace)}/notes/generate`, { ...input, request_id: requestId }, signal, { replay: false }).then(r => r.job);
export const readNotesJob = (id: string, signal?: AbortSignal) => request<Job>("GET", `/jobs/${enc(id)}`, undefined, signal);
export const cancelNotesJob = (id: string, requestId = newRequestId(), signal?: AbortSignal) =>
  request<Job>("POST", `/jobs/${enc(id)}/cancel`, { request_id: requestId }, signal, { replay: false });
export const readImportReceipt = (workspace: string, requestId: string, signal?: AbortSignal) =>
  request<{ result: IngestionResult | null }>("GET", `/workspaces/${enc(workspace)}/sources/import-receipts/${enc(requestId)}`, undefined, signal).then(r => r.result);
export const importNotesText = (workspace: string, text: string, name: string, requestId: string, signal?: AbortSignal) =>
  addSource(workspace, { text, name }, requestId, signal);
export const importNotesFile = (workspace: string, file: File, requestId: string, signal?: AbortSignal) =>
  addSource(workspace, { file }, requestId, signal);
export const importNotesUrl = importPublicUrl;

/** File identity for explicit reselection after refresh; file bytes are never put in localStorage. */
export async function fileDigest(file: File): Promise<string> {
  if (!crypto.subtle) throw new Error("File upload recovery needs HTTPS or localhost. Paste text or add a URL on this connection.");
  const bytes = typeof file.arrayBuffer === "function" ? await file.arrayBuffer() : await new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(new Error("Couldn't read this file. Select it again."));
    reader.readAsArrayBuffer(file);
  });
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}
