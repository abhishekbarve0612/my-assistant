# Notes engine: evidence (2026-10-28)

Plan: https://claude.ai/artifact/3njWYoMHKm4yuTk8xXYpkg (revision 2, approved "go" with all six
recommendations, plus his note that the highlights, stickies, comments and bookmarks are placed
by the assistant as a teacher). Backend, extension and check set; the app's screens are in the
UI handoff, `docs/build/2026-10-23-agent-quality-frontend-handoff.md` section 16. Tested in demo
mode (fake models only); the live run below needs his key.

## What was built

| Phase | What | Where |
|---|---|---|
| N1 | Cleaner input: main content of web pages (trafilatura; Defuddle in the extension), heading paths, PDF layout (running heads, page numbers, hyphenation, headings from outline or font size, code indentation), Word files, Mac OCR for scans and images (optional `ocr` extra), older sources re-read | `sources/web.py`, `sources/pdf.py`, `sources/docx.py`, `sources/ocr.py`, `sources/reextract.py` |
| N2 | Better picks: near-duplicates dropped, varied chunks (MMR) with a per-source share, "this looks like a source you saved" on save | `retrieval/diversity.py` |
| N3+N4 | The engine: points with exact quotes (light tier, cached per source revision), repeats merged across sources, points already in his notes marked; one compose call for short material, else outline, sections (each given only its points) and finish; the teacher's marks checked (citations resolve, at most 2 stickies, 2 margin notes, 6 highlights per section, a check per section, chart numbers from cited quotes, drawable figures); hand-drawn or clean sketches drawn by the app; a no-model note from the sources' own sentences; flashcards to recall | `notes/points.py`, `notes/engine.py`, `notes/spec.py`, `notes/render.py`, `notes/sketch.py`, `notes/extractive.py`, `agent/prompts/note*.md` |
| N5 | Other forms: printed page with answer key, PDF via local Chrome, one-page sheet, Anki deck, listen script | `notes/forms.py` |
| N6 | Binder: reading order, unit map, shared glossary, recall progress, unread and new-since-read | `notes/binder.py` |
| N7 | Ways in: `make_notes` chat tool (sources or links), extension "Save and make notes", Web Notes drafts in "From assistant" written the way the Web Notes editor writes | `notes/tools.py`, `extension/`, `notes/web_notes.py` |
| N8 | His own marks layer: not built, kept for later as he asked | |
| N9 | 12-source check set and `python -m assistant notes-check [--live]` | `tests/fixtures/notes/set`, `notes/check.py` |

Migration 1160 adds `note_points`, `note_builds`, `note_drafts` and `note_reads`. Points are
tied to their source revision, so deleting a source deletes the points read from it.

## Checks run

- `uv run pytest`: 1056 passed (new: `test_notes_input.py`, `test_notes_picks.py`,
  `test_notes_engine.py`, `test_notes_forms.py`, `test_notes_web_notes.py`).
- `npx vitest run src/features/capture`: 13 passed (extension: Defuddle, selection HTML,
  "Save and make notes").
- The Web Notes catalog the draft writer leaves passes the Web Notes editor's own
  `validateCatalog` (run from the web-notes repo in the test).
- A PDF of a printed note was made by headless Chromium and read back (four pages: sticky and
  highlights keep their colours, answer key on its own page).
- `ruff check` and `ruff format --check` on every changed file: clean.

## Check set, no model (`python -m assistant notes-check`)

| Source | Sections | Points | Cited | Marks | Figures | Stickies | Checks | Cards | Problems |
|---|---|---|---|---|---|---|---|---|---|
| 01-blog.html | 2 | 10 | 10 | 0 | 0 | 0 | 2 | 4 | none |
| 02-handbook.pdf | 4 | 22 | 22 | 0 | 0 | 0 | 4 | 8 | none |
| 03-raft.md | 4 | 12 | 12 | 0 | 0 | 0 | 4 | 8 | none |
| 04-hashmap.md | 4 | 10 | 10 | 0 | 0 | 0 | 4 | 8 | none |
| 05-btree.html | 4 | 11 | 11 | 0 | 0 | 0 | 4 | 8 | none |
| 06-kafka.md | 4 | 11 | 11 | 0 | 0 | 0 | 4 | 8 | none |
| 07-rate-limiting.md | 4 | 9 | 9 | 0 | 0 | 0 | 4 | 8 | none |
| 08-transactions.md | 4 | 9 | 9 | 0 | 0 | 0 | 4 | 8 | none |
| 09-cap.md | 4 | 8 | 8 | 0 | 0 | 0 | 4 | 8 | none |
| 10-lru.md | 4 | 7 | 7 | 0 | 0 | 0 | 4 | 8 | none |
| 11-binary-search.md | 4 | 8 | 8 | 0 | 0 | 0 | 4 | 8 | none |
| 12-cdn.txt | 1 | 3 | 3 | 0 | 0 | 0 | 1 | 2 | none |

Every citation resolves and every cited quote is word for word in its source; every form can
be made. Without a model there are no marks, figures or stickies: those are the teacher's.

## Still needs him

- The live run: `uv run python -m assistant notes-check --live --budget 2` (about 25 calls
  across the 12 sources; the report and each note's page land in `notes-check/`). Read three
  or four of the pages: are the marks on the right words, are the stickies the real traps?
- A real "Save and make notes" from Chrome after reloading the extension (version 1.2.0).
- The screens (section 16 of the handoff).
