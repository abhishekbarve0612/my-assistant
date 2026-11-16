# Study Notebook delivery evidence

Completed: 15 November 2026. Branch: `codex/study-notebook`.

## Delivered workflow

Learning → Notebook is a typing-first rich writing surface backed by owner-authored
Library notes. It supports titles, headings, lists, code/language coloring, tables,
collapsible passages, inline images, highlights, text colors and optional study blocks.
Pages have sections, source references, attached/detached margin notes, focus, history,
explicit copy conversion for older notes, move/Trash and the Library's restore/search.

Drafts retain local writing and exact pending save identities. Conditional host
checkpoints precede immutable Library revisions. Canonical JSON, safe HTML and search
chunks publish atomically. Conflicting versions remain recoverable. Saving or formatting
never starts a model call.

Explicit Clean up, Organize, Check against source and Expand actions show scope/cost
before dispatch and propose reviewable changes. Organize can promote headings and move
sibling text blocks; it does not invent an unrelated document. Acceptance is an owner
transaction with exact scalar targets, history and provenance. Changed text makes older
suggestions stale. Source selection and quotation ingestion reuse existing source services.
A reference URL alone is not evidence the assistant read that page.

Clean and Handwritten presentations preserve selectable text and monospace code.
Handwritten uses locally bundled Kalam under the included Open Font License. Export is
self-contained HTML and printable pages, with browser Print → Save as PDF. The backend
also supports explicit local PDF generation when its Chromium printer is available.

Existing Letters/Write and Notes article generation keep their routes. Legacy HTML/
Markdown notes retain their editor and assessment; notebook pages use the rich editor
and their own assistance rather than unsafe polished-HTML replacement.

## Verification

- Focused document, storage/replay, rollback, route, patch, assistance, presentation,
  export/lifecycle and existing Library checks passed during development.
- Final full backend regression: 1,602 passed, 2 skipped. The subsequent policy import
  ordering cleanup also passed its 17 policy/assistance checks.
- Full frontend regression: 164 files / 803 tests passed.
- Production build and TypeScript check passed; Vite reports large chunks, including the
  lazily loaded rich editor. This is an explicit performance limit, not a failed build.
- Changed Python files passed Ruff; git whitespace checks passed.
- Static UI audit: no reported violations. It does not substitute for browser checks.
- Browser: disposable demo data at `http://127.0.0.1:49342`; creation, typing, saving,
  annotation, focus, handwritten preview and reload recovery observed without page errors.
  Desktop 1440×1000 and narrow 390×844 were sampled. The narrow default folds formatting
  and page navigation to leave the writing surface available. Screenshots live in `/tmp`.

The frontend suite uses `NODE_OPTIONS=--no-experimental-webstorage` with two workers
to let jsdom provide browser storage; the newer Node runtime otherwise exposes an
unusable global storage object. The unconfigured run failed across existing screens
and was rerun with that environment corrected.

The installed BrowserAct tool had no configured browser/API key; regular Playwright
was used for local verification. The 12ui hosted reference request failed to fetch;
implementation preserved the maintained application design system instead. DESIGN.md
was extended without replacing its existing theme and workflow decisions.

The [independent review](../review/2026-11-14-study-notebook-implementation-review.md)
records required corrections and their verification.

## Scope and practical limits

- OCR, pen input, recall preparation and notebook-to-engine generated study guides are
  outside this release. Writing, formatting and export work without a configured model.
- Live rewrite accuracy, analogies and source judgments need a separately bounded live
  evaluation; demo/scripted results prove mechanics only. No paid calls were made.
- Checkpoints are retained in the initial release to preserve uncertain operations;
  long sessions can grow retained history. Blob digests deduplicate identical snapshots.
- Offline recovery covers a previously loaded page with usable local storage. It is not
  full offline navigation or distributed collaborative editing. A shared awake host is
  needed for access from another device.
- Already exported files and disconnected-device local recovery are outside immediate
  server erasure. The existing ownership/deletion rules apply to the server's records.
- Visual samples cover the stated widths and themes; they do not certify every native
  wrapper, device, keyboard, font script or theme combination.

## Follow-on, 16 November 2026: study from a page

Merged `codex/study-notebook` into `main` (it merged cleanly with the Render deploy commit)
and added the first follow-on outputs from the spec's "Later study outputs":

- **Study panel** on a notebook page (toolbar → Study). Everything uses the saved revision;
  the page itself is never changed.
- **Recall questions**: `POST /notebooks/pages/{id}/recall-questions` reuses the existing
  "Make recall questions" path (`learning/recall_from.py`). 3-5 questions wait on Practice
  for the owner's OK; once per page revision. No auto-enrolment.
- **Study guide from a page** (the notebook-to-engine adapter):
  `POST /notebooks/pages/{id}/study-guide/estimate` snapshots the page as a source named
  `Notebook page: <title>` (no model call; the same words reuse the same source revision)
  and returns the notes engine's reach and cost bound. `POST .../study-guide` with the same
  `request_id` queues `make_notes` over that snapshot plus the page's readable attached
  sources (unavailable ones are listed and left out). The engine focus tells the model the
  page is the owner's understanding, not an authority, and to say where page and sources
  differ. The guide is a separate `study_guide` record; `GET .../study-guides` lists the
  links (table `notebook_study_guides`, migration 1470).
- **Bounded draft history**: a daily worker task (`notebooks.prune_checkpoints`) removes
  draft checkpoints older than two days, keeping the newest 20 per page and the active
  draft's checkpoint. Committed revisions are untouched; freed blobs go with the existing
  orphan-blob sweep. This answers the "long sessions can grow retained history" limit.
- **Lock file**: `web/package-lock.json` was out of sync with `package.json`
  (`@floating-ui/dom`), so `npm ci` (used by `render.yaml`) failed. Regenerated.

Model note: notebook assistance runs on the `conversation` tier, which on the Mac is the
owner-chosen chat model. The 10 Nov review found gpt-5-nano too weak for careful edits; set
`ASSISTANT_POLICY_MODELS` for `notebook_assist` (and the `note_points`/`notes_*` policies a guide uses) to a stronger
model before trusting live suggestions. OCR is still not built (it needs a local OCR engine
on the Mac; images must not be uploaded silently).

Tests: `tests/test_notebook_study.py`, `web/src/features/notebooks/__tests__/NotebookStudy.test.tsx`.
