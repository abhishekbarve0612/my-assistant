import { request } from "./client";
import type {
  PageState,
  NotebookDocument,
  SelectionTarget,
} from "./notebooksTypes";
export type { PageState, NotebookDocument, SelectionTarget };
export interface NotebookEntry {
  id: string;
  kind: "folder" | "my_note" | "study_guide";
  title: string;
  representation: "notebook" | "legacy";
  children?: NotebookEntry[];
}
export interface NotebookIndex {
  owner_id: string;
  library_revision: string;
  registrations: { root_id: string; title: string; is_unfiled: boolean }[];
  entries: NotebookEntry[];
  drafts: { page_id: string; revision: number; updated_at: string }[];
  trash: { id: string; title: string }[];
}
const enc = encodeURIComponent;
export const notebookWrite = <T>(
  method: "POST" | "PUT",
  path: string,
  body: object,
) => request<T>(method, path, body, undefined, { replay: false });
export const listNotebooks = (wid: string) =>
  request<NotebookIndex>("GET", `/workspaces/${enc(wid)}/notebooks`);
export const getNotebookPage = (pid: string, revision?: string) =>
  request<PageState>(
    "GET",
    `/notebooks/pages/${enc(pid)}${revision ? `?revision=${enc(revision)}` : ""}`,
  );
export const getNotebookDraft = (wid: string, pid: string) =>
  request<PageState>(
    "GET",
    `/workspaces/${enc(wid)}/notebooks/pages/${enc(pid)}/draft`,
  );
export const registerNotebook = (wid: string, body: object) =>
  notebookWrite<{ root_id: string }>(
    "POST",
    `/workspaces/${enc(wid)}/notebooks`,
    body,
  );
export const checkpointNotebook = (wid: string, pid: string, body: object) =>
  notebookWrite<PageState>(
    "PUT",
    `/workspaces/${enc(wid)}/notebooks/pages/${enc(pid)}/draft`,
    body,
  );
export const commitNotebook = (wid: string, pid: string, body: object) =>
  notebookWrite<PageState>(
    "POST",
    `/workspaces/${enc(wid)}/notebooks/pages/${enc(pid)}/commit`,
    body,
  );
export interface NotebookSuggestion {
  id: string;
  page_id: string;
  action: string;
  state: string;
  revision: number;
  accepted_ids: string[];
  dismissed_ids: string[];
  stale: boolean;
  result: {
    summary: string;
    coverage: string;
    patches: {
      id: string;
      block_id: string;
      start: number;
      end: number;
      quote: string;
      replacement: string;
      explanation: string;
      code_change: boolean;
      block_type?: string;
      after_block_id?: string;
      source_ids?: string[];
    }[];
  } | null;
  job: { state: string } | null;
}
export const requestNotebookAssistance = (pid: string, body: object) =>
  notebookWrite<{ id: string }>(
    "POST",
    `/notebooks/pages/${enc(pid)}/assistance`,
    body,
  );
export const listNotebookAssistance = (pid: string) =>
  request<{ items: NotebookSuggestion[] }>(
    "GET",
    `/notebooks/pages/${enc(pid)}/assistance`,
  );
export const decideNotebookSuggestion = (aid: string, body: object) =>
  notebookWrite<{ page: PageState }>(
    "POST",
    `/notebooks/assistance/${enc(aid)}/decisions`,
    body,
  );
export const restoreNotebookRevision = (pid: string, body: object) =>
  notebookWrite<PageState>(
    "POST",
    `/notebooks/pages/${enc(pid)}/restore`,
    body,
  );
export const previewNotebookConversion = (noteId: string, revision: string) =>
  notebookWrite<{
    document: NotebookDocument;
    warnings: string[];
    workspace_id: string;
  }>("POST", "/notebooks/conversion-preview", { note_id: noteId, revision });
export const convertNotebook = (wid: string, body: object) =>
  notebookWrite<PageState>(
    "POST",
    `/workspaces/${enc(wid)}/notebooks/convert`,
    body,
  );
export const estimateNotebookAssistance = (pid: string, body: object) =>
  notebookWrite<{
    upper_bound_usd: number | null;
    live: boolean;
    model: string | null;
    characters: number;
  }>("POST", `/notebooks/pages/${enc(pid)}/assist-estimate`, body);
export interface StudyGuideEstimate {
  characters: number;
  calls: number;
  shape: string;
  upper_bound_usd: number | null;
  live: boolean;
  models: string[];
  page_source: { source_id: string; revision: string; name: string };
  attached_sources: number;
  unavailable_sources: string[];
}
export interface NotebookStudyGuide {
  job_id: string;
  page_id: string;
  note_revision: string;
  state: string;
  skipped?: string | null;
  guide: { note_id: string; title: string } | null;
  created_at: string;
}
export interface StudyFromPageBody {
  note_revision: string;
  request_id: string;
  length?: "short" | "standard" | "deep";
  focus?: string;
}
export const estimateNotebookStudyGuide = (pid: string, body: StudyFromPageBody) =>
  notebookWrite<StudyGuideEstimate>(
    "POST",
    `/notebooks/pages/${enc(pid)}/study-guide/estimate`,
    body,
  );
export const makeNotebookStudyGuide = (pid: string, body: StudyFromPageBody) =>
  notebookWrite<NotebookStudyGuide>(
    "POST",
    `/notebooks/pages/${enc(pid)}/study-guide`,
    body,
  );
export const listNotebookStudyGuides = (pid: string) =>
  request<{ items: NotebookStudyGuide[] }>(
    "GET",
    `/notebooks/pages/${enc(pid)}/study-guides`,
  );
export const makeNotebookRecallQuestions = (pid: string, body: StudyFromPageBody) =>
  notebookWrite<{ job_id: string; state: string }>(
    "POST",
    `/notebooks/pages/${enc(pid)}/recall-questions`,
    body,
  );
