import { request } from "./client";
export interface EditorDevice { id: string; name: string; editor: string; created_at: string; paired_at: string | null; last_used_at: string | null }
export interface EditorPair { id: string; name: string; code: string; expires_at: string }
export interface EditorPreferences { nudges: boolean; stuck_minutes: number; hourly_cap: number; excludes: string[]; keep_days: number }
export const listEditors = (signal?: AbortSignal) => request<EditorDevice[]>("GET", "/ide/devices", undefined, signal);
export const pairEditor = (name: string, signal?: AbortSignal) => request<EditorPair>("POST", "/ide/devices", { name }, signal, { replay: false });
export const unpairEditor = (id: string, signal?: AbortSignal) => request<{ revoked: string }>("DELETE", `/ide/devices/${encodeURIComponent(id)}`, undefined, signal, { replay: false });
export const getEditorPreferences = (signal?: AbortSignal) => request<EditorPreferences>("GET", "/ide/settings", undefined, signal);
export const saveEditorPreferences = (value: EditorPreferences, signal?: AbortSignal) => request<EditorPreferences>("PUT", "/ide/settings", value, signal, { replay: false });
export type EditorTarget = "thread" | "workshop" | "dsa" | "interview";
export interface FolderLink {
  id: string; label: string; mode: "extension" | "watch"; root_path: string; state: "linked" | "paused" | "ended";
  target: { kind: EditorTarget; id: string }; workspace_id: string; thread_id: string;
  view: "shared" | "at_end"; revealed: boolean; device: { name: string; editor: string } | null;
  files: number; last_sync_at: string | null; excludes: string[];
}
export interface FolderState {
  link: FolderLink; running_turn_id: string | null;
  step: null | { title: string; files: { path: string; purpose: string; exists: boolean }[] };
  check: null | { at: string; scope: string; state?: string; summary?: string };
  notes: { check: string; result: string; message: string; path: string | null; line: number | null; end_line: number | null }[];
}
export const getFolderLink = (kind: EditorTarget, id: string, signal?: AbortSignal) => request<{ link: FolderLink | null }>("GET", `/ide/links/for/${kind}/${encodeURIComponent(id)}`, undefined, signal).then((r) => r.link);
export const getFolderState = (id: string, signal?: AbortSignal) => request<FolderState>("GET", `/ide/links/${encodeURIComponent(id)}/state`, undefined, signal);
export const shareFolder = (kind: EditorTarget, targetId: string, rootPath: string, requestId: string, signal?: AbortSignal) => request<FolderLink>("POST", "/ide/watch", { target_kind: kind, target_id: targetId, label: rootPath.split("/").filter(Boolean).at(-1) ?? "Practice folder", root_path: rootPath, request_id: requestId }, signal, { replay: false });
export const changeFolderLink = (id: string, action: "pause" | "resume" | "end", signal?: AbortSignal) => request<FolderLink>("POST", `/ide/links/${encodeURIComponent(id)}/${action}`, {}, signal, { replay: false });
export const checkFolderStep = (id: string, requestId: string, signal?: AbortSignal) => request<{ submission_id?: string }>("POST", `/ide/links/${encodeURIComponent(id)}/checks`, { scope: "step", request_id: requestId }, signal, { replay: false });
