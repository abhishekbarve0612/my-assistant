# Study Notebook implementation review

Date: 14 November 2026. Scope: the isolated `codex/study-notebook` implementation.

A separate read-only reviewer inspected the implementation against the approved design
and identified the following material issues. The author reconciled them in one fix pass.

| Finding | Correction and evidence |
| --- | --- |
| Replaying an older pending save could mark newer typing as saved | Pending envelopes now retain their submitted generation; acknowledgements cannot replace a later generation. Deferred-response and lost-response retry tests cover this. |
| Acceptance could overwrite typing made while awaiting the response and bypass undo | Acceptance checks the submitted local generation. Matching results enter the existing editor as a transaction; newer local text is preserved. Ordinary undo is saved as another owner change. |
| Accepted changes left the host draft on the old document | Acceptance now creates a canonical checkpoint and advances the active draft in the same transaction as the Library revision and decision event. A two-patch acceptance/replay test verifies the residual state and history. |
| Source-derived output leaked through nested job results | Assistance reads expose job status metadata only. Source removal also invalidates retained assistance result blobs and job result bodies; a regression verifies the response cannot include raw job results. |
| Source selection, conversion/history, organization and search controls were unreachable | Added existing-source and explicit quotation attachment, legacy-copy preview, revision history/restore, section creation, page movement/Trash, and existing full-text material search. |
| Conflicts only offered an endlessly stale retry | Definitive refusals no longer remain uncertain commands. Compare, preserve-as-another-page and explicit latest-host recovery are available. Uncertain commands retain their exact identity and do not automatically dispatch again. |
| Export omitted sources, accepted origin labels and annotation context | The projection now carries those labels/context and study-block headings in both presentations. Projection and presentation tests cover preservation. |
| Unknown-schema draft reads were editable | Server draft state now identifies unknown versions as read-only; the UI offers saved reading and original JSON download rather than mounting the editor. |

Further author verification found and corrected a stale editor-envelope title overwrite,
normalization of untitled checkpoints after commit, malformed node-type handling, forged
assistant origin labels, and moving a registered notebook root under another notebook.
Each has a focused regression. Shared Unicode fixtures pin frontend/backend canonical
serialization. Code edits remain explicit; source content and image bytes are bounded
before model context construction.

This review and its mechanical tests do not establish live factual/teaching quality.
No paid model evaluation was run. See the delivery evidence for actual regression and
browser results and the remaining limits.
