import { newRequestId, request } from "./client";
import type { Job, MaterialRef, NoteReview, ReviewJob, SourceLocation } from "./contracts";

export interface StoredReview {
  review_id: string;
  note_revision: string;
  job: Job | null;
  review: NoteReview | null;
}
export const listReviews = (noteId: string, signal?: AbortSignal) => request<{ items: StoredReview[] }>("GET", `/notes/${encodeURIComponent(noteId)}/reviews`, undefined, signal).then((r) => r.items);
export const requestStoredReview = (noteId: string, against?: MaterialRef[]) => request<ReviewJob>("POST", `/notes/${encodeURIComponent(noteId)}/reviews`, { ...(against ? { against } : {}), request_id: newRequestId() });
export const listSourceLocations = (id: string, revision?: string | null) => request<{ items: SourceLocation[] }>("GET", `/sources/${encodeURIComponent(id)}/locations${revision ? `?revision=${encodeURIComponent(revision)}` : ""}`).then((r) => r.items);
