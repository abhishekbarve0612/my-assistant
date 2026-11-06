# Dedicated Notes workspace — delivery evidence

Date: 6 November 2026. Branch: `codex/notes-workspace`.

## Delivered behavior

- Notes is a direct Learning destination at `/notes`. Select a workspace, supply a topic,
  text, URLs, files or existing sources, review the proposed explanation, then generate.
- Preparation reads bounded excerpts, proposes an outline/approach and up to three optional
  clarifications with usable defaults. Generation consumes the saved choices and answers.
- Optional research uses one configured app search and attempts at most three pages, with
  an eight-source ceiling. Per-page results remain visible after cancellation or failure.
- The shared notes engine writes adaptive articles with relevant original source context.
  Quizzes, flashcards and interview framing are optional. Saved articles use the existing
  Library reader, source references, immutable revisions and inert HTML isolation.
- Workspace-bound request identities, source snapshots and atomic publication checks protect
  against duplicates and stale input. Upload receipts allow read-only recovery; missing
  uploads can be retried by reselecting the same file and verifying its digest.
- Unconfirmed provider work can be explicitly set aside, retaining the job and research
  report under Earlier requests. Returning preserves material or the prepared approach and
  answers. It neither retries the work nor claims its provider cost was reconciled.
- Authentication, rate-limit and router errors during an uncertain replay preserve its
  original identity. Separate pasted resources receive distinct names.

No dependencies or database migrations were added. Existing assistant entry points and
owner-written notes remain available.

## Review and checks

An independent planning review tightened workspace idempotency, upload receipt recovery and
source snapshot timing. A separate whole-change review identified three material recovery
defects: trapped unconfirmed jobs, identity loss on rejected replay, and missing partial
research reports. All three were fixed and covered by failing-then-passing regressions.
The reviewer found no material visual defect in the supplied desktop/phone screenshots.

| Check | Result |
| --- | --- |
| `uv run --offline pytest -q` | 1,408 passed, 2 skipped |
| `npm --prefix web test -- --run --maxWorkers=2` | 731 passed across 151 files |
| `npm --prefix web run build` | Passed, including TypeScript checking |
| Ruff on all changed Python files | Passed |
| `git diff --check` | Passed |
| Desktop 1440×1000 / phone 390×844 | Inspected in the in-app browser |
| Source → preparation → generation → Library | Completed against a disposable demo backend |
| Explicit set-aside → preserved approach → refresh | Completed; instructions and earlier receipt survived |
| Browser warning/error log | Empty |

The default-concurrency frontend rerun timed out in four unrelated tests while the backend
suite ran concurrently. Those tests passed separately, then all 731 passed with two workers.
The full repository Ruff scan reports 60 existing errors exclusively in unmodified files;
none are in this change. The build retains its existing main-chunk size warning.

## Limits of this evidence

Models and search engines were scripted for automated tests. No paid live evaluation was
run. The browser used source-extracted demo output; this proves the workflow, not the
teaching quality of a live model. Tailored questions and rewritten explanations need a
configured live model. Topic research requires configured app search and existing spending
settings; provider-only search does not provide this flow's reusable source imports.

Browser samples cover Desk/light at the stated widths, not every theme/device combination.
External design-tool downloads were unavailable, so the established design system governed
the implementation. Screenshots and disposable preview data live outside the repository.
