import type { NotebookDocument } from "../../api/notebooksTypes";
export interface DraftEnvelope {
  document: NotebookDocument;
  generation: number;
  draftRevision: number;
  noteRevision: string | null;
  checkpointId: string | null;
  parentId: string | null;
  pending: {
    kind: "checkpoint" | "commit";
    generation: number;
    body: Record<string, unknown>;
  } | null;
}
const memory = new Map<string, DraftEnvelope>();
export const draftKey = (
  owner: string,
  wid: string,
  pid: string,
  device: string,
  tab: string,
) => `assistant:notebook:v1:${owner}:${wid}:${pid}:${device}:${tab}`;
export function readLocalDraft(key: string): DraftEnvelope | null {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : (memory.get(key) ?? null);
  } catch {
    return memory.get(key) ?? null;
  }
}
export function writeLocalDraft(key: string, value: DraftEnvelope): boolean {
  memory.set(key, structuredClone(value));
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
export function clearLocalDraft(key: string) {
  memory.delete(key);
  try {
    localStorage.removeItem(key);
  } catch {
    /* state remains unavailable */
  }
}
export function deviceIdentity() {
  try {
    let id = localStorage.getItem("assistant:notebook:device");
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem("assistant:notebook:device", id);
    }
    return id;
  } catch {
    return "unavailable-device";
  }
}
export function tabIdentity() {
  try {
    let id = sessionStorage.getItem("assistant:notebook:tab");
    if (!id) {
      id = crypto.randomUUID();
      sessionStorage.setItem("assistant:notebook:tab", id);
    }
    return id;
  } catch {
    return crypto.randomUUID();
  }
}
