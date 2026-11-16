export interface EditorNode {
  type: string;
  attrs?: Record<string, string | number | boolean | null>;
  text?: string;
  content?: EditorNode[];
  marks?: { type: string; attrs?: Record<string, string> }[];
}
export interface Annotation {
  id: string;
  label: "My example" | "Why?" | "Still unclear" | "Remember";
  body: string;
  quote?: string;
  anchor: {
    block_id: string;
    start?: number;
    end?: number;
    quote?: string;
  } | null;
  origin?: string;
}
export interface SourceAttachment {
  id?: string;
  label: string;
  url?: string;
  page?: string;
  timestamp?: string;
  source_id?: string;
  revision?: string;
  location_id?: string;
}
export interface Origin {
  id?: string;
  kind: "owner" | "source" | "assistant";
  block_ids: string[];
  assistance_id?: string;
  patch_id?: string;
  source_id?: string;
  revision?: string;
  owner_edited?: boolean;
}
export interface NotebookDocument {
  schema_version: 1;
  title: string;
  content: EditorNode;
  annotations: Annotation[];
  sources: SourceAttachment[];
  origins: Origin[];
}
export interface SelectionTarget {
  block_ids: string[];
  start: number;
  end: number;
  quote: string;
}
export interface PageState {
  page_id: string;
  workspace_id: string;
  note_revision: string | null;
  draft_revision: number;
  checkpoint_id: string | null;
  document: NotebookDocument;
  document_hash: string;
  parent_id: string | null;
  read_only: boolean;
  representation: "notebook";
  revisions?: {
    id: string;
    number: number;
    title: string;
    created_at: string;
  }[];
}
