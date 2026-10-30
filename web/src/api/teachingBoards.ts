import { request } from "./client";

export interface BoardNode { id: string; label: string; x: number; y: number }
export interface TeachingBoardData {
  id: string; workspace_id: string; thread_id: string; title: string; revision: number;
  unavailable: boolean; step: number; step_count: number;
  nodes: BoardNode[]; edges: { id: string; from_id: string; to_id: string; label: string }[];
  steps: { caption: string; visible: string[] }[];
  marks: { labels: Record<string, string>; connections: { from_id: string; to_id: string }[] };
}
export type BoardAction = { type: "next" | "previous" | "restart" | "clear_marks" } | { type: "label"; node_id: string; text: string } | { type: "connect"; from_id: string; to_id: string };
export const getBoard = (id: string, signal?: AbortSignal) => request<TeachingBoardData>("GET", `/learning/boards/${encodeURIComponent(id)}`, undefined, signal);
export const createBoard = (body: { workspace_id: string; thread_id: string; fixture_id: string; request_id: string }) => request<TeachingBoardData>("POST", "/learning/boards", body);
export const actOnBoard = (id: string, body: { action: BoardAction; expected_revision: number; request_id: string }) => request<TeachingBoardData>("POST", `/learning/boards/${encodeURIComponent(id)}/actions`, body);
