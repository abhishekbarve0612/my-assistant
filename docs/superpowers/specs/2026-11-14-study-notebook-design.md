# Study Notebook: write while learning

Date: 14 November 2026.
Status: approved by the owner on 14 November 2026 ("Yes"). Implementation planning is
authorized; the build plan must be reviewed before product implementation starts.

## Intent and confirmed direction

The owner studies material on another device and uses this application to type the
concepts, definitions, examples, code and questions worth keeping. Rough, incomplete
notes must be useful immediately. Formatting and assistant help should support writing
without making every session an article-generation exercise.

The owner liked the proposed quiet editor, optional structures, explicit assistant
actions, reversible suggestions, study annotations, source capture and recall connection.
Input is typing and pasting only. Pen/stylus input, ink recognition and a drawing canvas
are excluded. A handwritten appearance is an optional output treatment after writing,
not an input method and not a reason to turn editable text into an image.

This package designs the notebook. A task-by-task implementation plan follows owner
review of this design. No product code, dependency installation, migration or paid model
evaluation is part of preparing this document.

## Current foundations

Inspected implementation and delivery documents establish:

- Write/scratchpad is the composition surface for Letters. It must keep its existing
  purpose, plain writing and draft recovery.
- `/notes` is the supplied-material/topic → preparation → generated-article workflow.
  It remains available, including its existing links and request recovery.
- `web/src/features/library/NoteEditor.tsx` edits owner-authored HTML/Markdown through
  a textarea. It has local draft recovery, explicit saving and stale-revision handling;
  it is not a rich writing editor.
- `src/assistant/library/service.py` supplies nested folders, `my_note` and
  `study_guide` records, immutable content revisions, owner-only changes to `my_note`,
  search extraction and operation receipts. Documents are limited to 2 MiB.
- `src/assistant/library/review.py` reviews an exact note revision and lets the owner
  accept a polished version. Its review can create learning attempts and recall
  proposals. Routine notebook editing assistance must not inherit those side effects.
- The notes engine has validated structured blocks, citations, examples, analogies,
  teacher marks and figures. Its existing forms depend on a structured generated build;
  arbitrary owner-written notes do not acquire those forms automatically.
- The safe reader provides application-owned styling, inert HTML, inline images and
  constrained content. Its current hand style covers selected annotations and drawings;
  a complete handwritten notebook presentation requires additional work.

References: [Notes workspace](2026-11-05-notes-workspace-design.md),
[Letters](2026-11-12-letters-design.md),
[notes-engine evidence](../../release/notes-engine-evidence.md).
CodeGraph supplied structural locations. Some supporting files are absent from its
file listing; the known renderer/forms files and documentation were read directly.

## Approaches and recommendation

| Approach | Benefit | Cost or mismatch |
| --- | --- | --- |
| Add study formatting to the Letters scratchpad | Reuses the quiet composition surface | Mixes learning documents with correspondence, and a single fresh-letter draft with many durable pages |
| Expand the existing Library textarea | Smallest change; keeps existing notes together | Does not provide the requested writing experience, structured annotations or dependable rich editing |
| Dedicated Study Notebook, backed by the Library | Writing gets its own workflow; notes, history and search stay in the existing system | Requires a rich document model, reliable checkpoints and a notebook-to-engine adapter |

Recommend the third approach. It develops the typing-first notebook discussed with the
owner and reuses the Library as the system of record. The owner has endorsed the product
direction and approved this design. The implementation plan records the remaining
builder choices and is reviewed before product implementation starts.

## Goals and boundaries

Success means the owner can open a page, type or paste without setup, organize it later,
ask for a specific improvement, inspect what would change and return to useful notes.
Saved content stays searchable, selectable, recoverable and exportable.

The first release includes rich writing, notebooks/sections/pages, focus, recovery,
basic source links, editable study annotations, the four assistance actions below and
a faithful clean/handwritten presentation with HTML/print export. Reading and writing
work without a model. Rough notes never require a polish or publish step.

Follow-on work includes screenshot/image OCR, recall/flashcard preparation and richer
study-guide generation from a notebook. These have explicit contracts below but are not
first-release acceptance requirements. Ordinary pasted images are in the first release;
extracting their text is later.

Not included: handwriting input, an infinite canvas, arbitrary positioned sticky notes,
multiplayer editing, a new sync service, databases/project management, executable code
blocks, automatic web research or background rewriting. The existing single persistent
host remains the server; a sleeping host does not provide remote availability.

## Product mechanics

### Enter, organize and find

Add **Notebook** under Learning at `/notebooks`, with a stable page editor route
`/notebooks/pages/{note_id}`. Keep **Notes** and `/notes` for article creation; describe
that destination as generating study articles rather than using the same name for two
writing workflows. Do not rename or repurpose **Write**.

A notebook registers a Library folder, either newly created or explicitly selected by
the owner. Its child folders are sections; descendants with canonical notebook documents
are editable notebook pages. Legacy `my_note` descendants appear as **Library note**
entries and open in their existing reader/editor, with explicit **Open in Notebook**
conversion available. Generated guides appear as **Study guide** entries and open in
their reader. Neither is silently converted, and only canonical notebook documents count
as notebook pages. Moving a legacy note into a notebook follows these same rules.
Reuse the same IDs, move/rename/trash/restore and
search; do not maintain a second folder hierarchy. Notebook registration is scoped to
owner/workspace, and its root cannot overlap another registered notebook root. Moving a
page between notebooks changes its location, not its identity or history. A page moved
outside a registered root remains an ordinary Library note.

New page opens immediately with an optional title. A device-generated stable page ID
and recoverable local draft exist before the network returns. Use a collision-safe
placeholder title when the first nonempty page is committed; no title dialog interrupts
typing. An untouched empty page is only a draft, not an empty Library record. An
**Unfiled** notebook is created lazily when the first page is committed without a chosen
notebook. Existing Library notes are not silently adopted or moved.

Offer recent pages, notebook navigation and search over saved page text, code,
definitions and annotation text. Uncommitted drafts are recoverable under drafts and
labelled as such, rather than represented as globally indexed content. Section and
notebook names retain existing duplicate-name rules.

### Type and format

Use a schema-based rich editor with native selection, undo/redo, input composition,
clipboard and keyboard behavior. Do not build an ad hoc `contenteditable` editor.
The exact maintained editor package is a planning-stage choice, justified against these
requirements before installation.

First-release content: paragraphs; three heading levels; bold/italic/underline/strike;
bulleted and numbered lists; quotations; inline code; code blocks with language, syntax
coloring and copy; simple tables; dividers; collapsible sections; links; pasted images
with alt text; and the study structures below. A small named text/highlight palette
uses theme tokens; exported colors remain legible. Text color never conveys the only
meaning of a warning or source label. Code indentation, whitespace and plain-text copy
must survive every save, suggestion and export.

Typing Markdown shortcuts and an optional slash menu are accelerators. Formatting is
also reachable through labelled controls; the menu is not required knowledge. Pasting
offers **Keep formatting** and **Plain text**, with safe formatting retained by default.
Imported styles/scripts/remote image requests are not executed. Unsupported clipboard
content degrades to visible text with a notice, never silently disappears.

Focus hides navigation and assistance until requested, keeps a visible exit and quiet
save status, and preserves the caret, scroll and selection on entry/exit. It is an app
writing mode; packaged native focus integration can be added separately. No assistant
chat pane opens automatically. The design uses existing theme tokens and familiar
controls, supports light/dark, keyboard-only use and visible focus, and has 44px targets.
At narrow widths, navigation and suggestions open as separate panels without covering
the active line. Visual mockups and rendered QA belong to implementation preparation.

### Study structures and annotations

Optional insertions are **Definition**, **Example**, **Comparison**, **Formula**,
**Common mistake** and **Question**. These are editable semantic blocks with sensible
initial fields, not mandatory page templates. Formula blocks initially accept typed
text/code; equation typesetting is not required for this release.

Sticky-style annotations attach to a stable block ID and, when needed, a text selection.
Labels include **My example**, **Why?**, **Still unclear** and **Remember**. They flow with
the document and collapse on small screens; they are not draggable canvas objects.
Deleting an anchor asks whether to remove its annotations or preserve them as detached
notes. A detached annotation keeps its quoted context and is visibly detached.

Owner additions and accepted assistant additions retain separate provenance in the
document. A quiet inspectable label identifies assistant additions; no permanent large
banner is required. Editing an accepted addition records an owner edit without erasing
its origin. Explicitly copied source quotations remain distinguishable from both.

### Ask for help

Assistance is requested on a selected passage or explicitly on the whole page:

| Action | Allowed change | Required constraint |
| --- | --- | --- |
| Clean up | Spelling, grammar and clearer wording | Preserve meaning; flag ambiguity rather than inventing an intended fact |
| Organize | Group points, improve headings and propose an order | Preserve examples, code, qualifications and open questions; show removals/merges |
| Check against source | Identify agreement, mismatch or missing support | Use explicitly attached readable source excerpts; show references and coverage limits |
| Expand | Propose an analogy, example, application or prerequisite | Mark additions as assistant explanations; never fabricate citations or claim verification |

An optional short instruction refines the chosen action. Whole-page action is never
inferred from a collapsed cursor. Code changes require a separate visibly identified
suggestion, including in Clean up. No action runs on typing, selection, page load or
polling. The owner can continue writing while a request runs.

Show before/after content, explanations where useful and any proposed deletions. Each
suggestion is accepted or dismissed independently; **Accept all** is offered only when
all included edits validate. Acceptance is an explicit owner action and an undoable
editor transaction, then saved as a new immutable revision. The assistant worker may
never mutate a `my_note` directly.

Every request snapshots page revision, canonical document hash, target block IDs and
exact target text/selection. Context and source excerpts are bounded; display scope and
coverage when only part of a page/source was read. No silent truncation or claim to have
checked the whole source. Without readable source material, **Check against source**
asks the owner to attach it; a general plausibility explanation is available through
Expand and labelled unverified. An attached URL alone is a reference, not evidence that
its contents were read. Nothing can verify material on the other device without input.

In the first release, any content change since the request snapshot makes unapplied
suggestions stale, even if it occurred elsewhere on the page. Keep the result readable
and copyable, but disable acceptance and offer a fresh explicit request. Do not guess a
new text offset or silently rebase. After accepting one valid suggestion, remaining
suggestions may be applied only through a validated residual patch set calculated from
that same base plus already accepted edits; ordinary typing invalidates it. Duplicate
quotes, deleted blocks, overlapping patches and changed code must not select another
occurrence by accident.

Reuse model policies, job status/cancellation, spending estimates and reservations.
Retain request identity after lost responses; refreshing cannot dispatch duplicate paid
work. A rejected/rate-limited recovery read is not proof the original job failed. Demo
mode explicitly offers no model-based correction. Routine assistance creates neither
mastery evidence, a learning attempt nor recall proposals.

For the first release, the older Library assessment/polished-review workflow remains
available for legacy notes and is unavailable for notebook-backed pages. Hide its request
and acceptance controls for notebook pages; the backend also rejects both before queueing
paid work or applying a raw HTML replacement. Existing assessment records remain readable
as historical feedback, but their polished versions cannot be accepted into a notebook
page. Adding assessment later requires an explicit rich-document adapter and its own
acceptance checks. This restriction does not affect the notebook's four assistance actions.

### Attach sources

First release: attach an existing source in this workspace or paste a labelled source
quotation and optional URL/page/timestamp. Pasted reference excerpts are stored through
the existing source ingestion path only when the owner chooses to attach them. Pasting
ordinary page text does not silently create a source record. Fetching an optional URL
requires an explicit import action through existing fetch/ingestion protections.

Store source ID, revision and location with supported passages. A source claim is
supported only when its referenced excerpt was actually supplied and resolves. Agreement
with a source is not a guarantee that the source itself is correct. Source deletion or
loss of access disables new use and marks affected citations unavailable; existing owner
writing remains. Late results must not publish newly accessible copies of deleted source
material. All reads and writes recheck owner/workspace and trashed state.

Follow-on OCR: paste/drop a screenshot, retain its original and display extracted text
for review before insertion. OCR substitutions in code, symbols and formulae must be
easy to inspect. Detect local OCR availability and report unsupported environments;
do not silently upload an image to an external OCR/model provider.

### Refine the presentation

**Presentation** offers **Clean** and **Handwritten** for the same saved content.
Switching styles does not invoke a model, paraphrase text or replace the editable page.
Handwritten uses a readable, redistributable locally bundled font for prose/headings,
restrained pen/highlighter colors and paper treatment. Code remains monospace; tables,
URLs and long technical terms remain legible. Never add random letter distortion,
fake corrections or decorative rotation to body text. Allow return to Clean instantly.

**Refine content** is Organize/Clean up, with the same review gate as above. It is
separate from presentation so a request for nicer-looking notes does not change meaning.
Optional assistant examples/stickies require Expand and acceptance first.

Export the selected revision in either style as self-contained safe HTML and a printable
page. Text stays selectable/searchable, source/provenance labels survive, images are
embedded within limits and no external font/CDN requests are needed. Use print CSS for
page breaks, tables, annotations and long code; prefer horizontal code scrolling on
screen and readable wrapping/continuation in print without altering copied code.
Browser Print → Save as PDF is always a documented path. Offer direct PDF only when the
existing local printer is available, with an actionable fallback otherwise. Do not route
an owner page through `forms.py` as though it had a generated `note_builds` record.

### Later study outputs

**Prepare for revision** is a separate explicit operation: propose recap, glossary,
questions and flashcards from a pinned page revision. Review/select before adding to
recall; no auto-enrolment, no mastery inference from writing or formatting.

**Make a study guide** may use a notebook-to-engine adapter and the existing editorial
brief. Snapshot the owner's page as authored material, keep attached original references
separate, and distinguish the owner's claims from independently sourced claims. Generated
guides are separate linked `study_guide` records, not replacements of notebook pages.
Existing engine forms then apply to their validated builds. This adapter is new work,
not an assumption that raw editor JSON already satisfies the notes engine schema.

## Storage, saving and compatibility

### Canonical document and Library projection

Use a versioned rich JSON document as the canonical editable notebook representation.
Blocks have stable IDs; semantic block data, marks, annotations, accepted-addition
provenance and source references are structured. The generated engine's schema is not
the editor schema: it has different limits and pedagogical defaults.

Add notebook registration, draft, per-revision document and assistance-result metadata
within the existing SQLite/blob architecture. Exact table and API names belong to the
implementation plan. Each committed document references the existing Library note and
its immutable revision. Its deterministic safe HTML is the Library content projection;
plain searchable text is derived from the same document. The document record, HTML
revision, current-revision pointer, search chunks and acceptance metadata commit
atomically. A crash may leave an orphan blob, never a current HTML revision with missing
editable data. Backup/export/restore include canonical documents, referenced assets,
notebook registrations and provenance; queue omission must not lose completed results.

Schema versions are validated server-side and client-side. Unknown versions open read-only
with export access; do not overwrite them with a degraded document. Retain the existing
2 MiB rendered-document ceiling and cap canonical JSON at 2 MiB too. Pasted images count
towards the rendered limit; refuse an oversized insertion while preserving the clipboard
and current draft. No arbitrary editor CSS, HTML attributes or executable content enters
the projection. Extend the safe-reader allowlist only for fixed semantic classes and
application-controlled palette tokens, with matching reader/export CSS.

Legacy HTML/Markdown notes keep working unchanged. **Open in Notebook** first offers a
conversion preview; unsupported content remains in the original and is reported. Create
a new editable notebook copy with a link to the original only after owner confirmation.
Do not change the old revision or silently strip it. Notebook-backed pages route to the
rich editor from Library. A legacy raw-editor API call against such a page must either
use the canonical notebook write path or be rejected; it cannot leave JSON and HTML out
of sync. Generated study guides retain their current reader/editor behavior.

### Draft recovery and concurrency

Persist editor transactions locally per owner/workspace/page/device, debounced by at most
300 ms; flush on blur/navigation where available, without promising an unload handler
will run. Show storage failure promptly and allow copying/exporting the current draft.
After a 750 ms typing pause, checkpoint the full canonical draft to the host using a
conditional draft revision. During continuous typing, checkpoint at least every 5 seconds
when connected. The status distinguishes **On this device**, **Saving**, **Saved to host**,
**Offline**, **Save failed** and **Conflict**. A local write alone never says synced.

When a host checkpoint is acknowledged, schedule a committed Library revision at the
next 30-second boundary while dirty, or immediately on **Save revision**, assistance,
export or page switch. Flush best-effort on navigation; on restart, recover the latest
acknowledged host draft even if it was never committed. Commit only changed content,
and pin the exact requested checkpoint so in-flight typing is never accidentally included
in an older command. No focus loss or background event starts a model call.

Only one active host draft branch per page is used for ordinary editing. A second tab
or device with an old draft revision keeps its local branch and displays a conflict;
there is no last-writer-wins replacement or automatic merge. Offer compare, save local
writing as a separate page, or explicitly replace from an identified latest base. A late
acknowledgement must not clear newer local edits. Draft identities, hashes and replayable
request IDs survive refresh and response loss. Reject reusing an ID for changed content.
Recovery from an uncertain save queries/replays that exact operation before new writes
are allowed to overwrite its result. Offline editing is supported for an already loaded
page with working local storage; full offline navigation and distributed collaboration
are not promised. A shared host enables cross-device access when online.

Restore history by copying a chosen immutable document into a new current revision,
not rewinding the history pointer. Reverting an accepted suggestion must retain its
acceptance receipt/history while restoring the owner's content. Trashing preserves
recoverability; permanent deletion and workspace export/deletion include new notebook
data, local recovery cleanup and source/job provenance under existing privacy rules.

## Delivery sequence and acceptance

Implementation should proceed in these dependent slices. These are design milestones,
not authorization to start coding or a substitute for the implementation plan.

1. **Reliable notebook writing.** Canonical model and Library integration; registration,
   page lifecycle, rich editor, organization/search, source attachment, annotations,
   focus and draft/revision recovery. Owner notes remain usable with no model configured.
2. **Reviewed assistance.** Four explicit actions, exact snapshot/patch validation,
   bounded source context, provenance, durable jobs, stale results and cost/replay behavior.
3. **Presentation and export.** Faithful Clean/Handwritten styles, safe self-contained
   export and print/PDF fallback. First release is accepted only after all three slices.
4. **Separate follow-on:** OCR, revision preparation and notebook-to-engine study guides.
   Plan these after the owner has tried the writing loop; do not bury them in slice 1.

Acceptance must demonstrate:

- Create an untitled rough page without setup; paste a definition, highlighted passage,
  table, screenshot and indented code; refresh/restart and recover the latest saved state.
- Move/rename/trash/restore the same page without losing links, source references or
  history; search finds text in annotations and code after commit.
- Typing, selection, undo/redo, composition input and keyboard navigation remain stable
  across formatting, focus and suggestion review. Test Unicode, duplicate target text,
  long unbroken terms, large paste and editor schema round-trips.
- Two tabs/devices, delayed acknowledgements, offline changes, storage failure, lost
  create/checkpoint/commit responses and a restart between checkpoint and commit preserve
  all branches without silent overwrite or duplicate pages.
- Assistance changes nothing before acceptance. Independent accepts, accept-all, undo,
  dismiss, a typed edit during a job, overlapping patches and late results obey the
  documented snapshot rules. Cleanup of a sentence cannot silently rewrite its code.
- Source checking cites the supplied revision/excerpts, reports partial coverage and
  handles absent/deleted/inaccessible sources. Routine assistance creates no learning
  attempts, recall items or personal-memory records.
- Disabled models, exhausted budgets, cancellation and uncertain paid dispatch leave a
  usable editor and recoverable receipts. Reload/status polling has no paid side effects.
- Legacy notes in newly registered/populated folders and notes moved into notebooks stay
  labelled Library entries until explicit conversion. Legacy notes remain intact;
  conversion reports unsupported content; every notebook
  committed revision has canonical data; legacy writes cannot desynchronize it. Export/
  backup and restore round-trip documents, assets, annotations and accepted provenance.
- The old assessment UI and direct request/accept endpoints refuse notebook pages before
  paid dispatch or mutation; legacy notes still support assessment and polished acceptance.
- Clean and Handwritten preserve identical words, code and references. Inspect long
  pages, tables, images and annotations at desktop/narrow widths, light/dark, zoom and
  printed/PDF pages; no clipped content or inaccessible text colors.
- Use fake models and disposable data for mechanical tests. Human review of live
  corrections/teaching quality is a separate evaluation with an owner-supplied cost cap;
  fake-model passes do not establish factual or pedagogical quality.

## Decisions made for review and builder latitude

Approved defaults: a dedicated Notebook destination; existing Library ownership/tree;
structured canonical data with safe HTML projection; reviewed rather than automatic
rewrites; conservative stale-result handling; deterministic handwritten presentation;
explicit conversion of legacy notes; no legacy assessment/polish on notebook-backed pages
in the first release; OCR and recall integration after the first writing release. The
owner may revise these through an explicit scope change.

Leave package selection, endpoint/table names, font choice/license verification, exact
palette shades and component decomposition to implementation planning, within the
contracts above. Use existing React/TypeScript and Python services, recovery conventions
and themes. Do not modify source-app checkouts or personal notes repositories. Visual
design should be reviewed before implementing the complete editor surface.
