# Daily debrief UI — Codex handoff

Date: 24 October 2026. The owner requested DSA and auditor UI work together. The auditor's approved product name is **Daily debrief**. Backend and section 13 of the agent-quality frontend handoff arrived at `e070107`; the UI is now implemented in the working tree.

## Available surfaces

- Today: compact strength/findings/improvement card, factual session/record counts, hard-day note, model/template provenance, phone Show all, shared evidence sheet, corrections, task/tone feedback and dismissal.
- Quiet writing status with twelve bounded read-only checks; checking never starts generation. Explicit Look over today so far appears after 17:00 in the owner's configured timezone, preserves uncertain-run recovery across navigation and respects the server's twice-daily refusal.
- Planned focus suggestions stay in the workspace day plan. Shared commission cards now support suggested-state Accept, Accept smaller version and Not now, and explain Why. A newly completed background debrief refreshes both plans and unplanned suggestions immediately. Card-only tasks show effort, finish condition and smaller version.
- Settings: enabled, local write-after time, gentle/direct/blunt tone, one-to-three maximum tasks and Telegram inclusion. Explicit save, local draft recovery, inline time errors, and checking saved preferences after a lost response.
- Me → Look back: latest thirty dated debriefs, stored detail and evidence. History reads never generate another debrief. Settings, history and Today modules load independently.

## Correctness and recovery

All debrief writes opt out of automatic transport replay. Pending feedback and manual-run intent survive navigation. A lost line correction/task-dismissal response is read back; otherwise further writes require checking saved records/preferences. Tone feedback reports the actual returned settings, including when already at a limit. An uncertain correction can close its evidence sheet to reach recovery outside it.

The frontend preserves source kind/ID pairs, quotes and backend ordering. It does not recompute repeats, weak/slipping topics, evidence exclusions, hard-day rules or time budgets. DSA recap IDs are separated from their dimension suffix and resolved through the canonical session/thread; DSA events match actual session event IDs. Interview scores resolve through stored feedback rather than treating question IDs as session IDs. Deleted, corrected or older-than-window evidence is explicitly unavailable.

## Connection gaps to retain

1. **Note-review deep links — closed in continuation:** the scoped evidence read projection now supplies note/review IDs, and the UI opens the exact saved review and cited mark. See `2026-10-24-codex-note-review-ui.md` for the narrow backend bridge and current cumulative package.
2. **Labs — closed in continuation:** workspace Practice now includes the lab runner and exact stored-run links. See `2026-10-24-codex-labs-ui.md` for contracts, current verification and the newer cumulative package.
3. **Reference resolution cost:** DSA-event and interview-score deep links may inspect candidate stored sessions to establish exact ownership. A small owner-scoped resolver returning canonical destination IDs would avoid these bounded history scans and support older records.
4. **History window:** this version displays thirty debriefs and reads up to ninety days of live evidence. It labels both limits. Older/deleted/excluded records do not cause invented evidence or destinations.

## Verification

`web/src/api/__fixtures__/debrief-contract.json` contains actual FastAPI response shapes from an isolated archive of `e070107`, using a temporary database and deterministic recorded feedback. No worker/model/network call was used to create the fixture. It includes empty/writing/ready/corrected/dismissed records, history, settings, evidence, owner run, suggested actions and the real day plan. Two frontend contract tests consume it.

The isolated backend DSA/debrief suite passed **52 tests**. Final verification: **416 frontend tests across 89 files** passed with `NODE_OPTIONS=--no-experimental-webstorage`; typecheck and production build passed. The main bundle is approximately **490 kB / 141 kB gzip**, and separately loaded debrief modules avoid a large-chunk warning. The strict static UI audit reported zero findings and `git diff --check` passed. All six target-link regressions and the accepted-smaller/partial-failure regressions are included in that total.

Independent review found and prompted fixes for the uncertain evidence-sheet deadlock, newly generated planned suggestions lacking acceptance controls, and inaccurate generic task/evidence links. A follow-up caught suggested shrinking losing its plan slot; Accept smaller version now accepts first, preserves partial acceptance if shrinking fails, and replans only after a successful shrink. Both reviewers confirmed the scoped fixes without further findings. Regression tests cover lost writes, remount recovery, owner timezone, bounded polling, exact DSA recap references, card-only Not now and the integrated writing-to-ready plan transition.

Browser screenshots, narrow-viewport/virtual-keyboard rendering and device audio remain unverified: the available environment refused the local preview listener (`listen EPERM`), and no prior preview was listening. Static/component checks do not establish rendered correctness. The official DESIGN.md linter could not reach npm (`ENOTFOUND`); no dependency was installed. No backend edits/merge, owner-data migration, live evaluation, commit, push, deployment or publication was performed.

## Final delivery

Target-aware destinations are shared by card-only tasks and ordinary day-plan actions. DSA problems preserve workspace/problem, interview questions load the exact question in practice mode and require an explicit Start, and recall/misconception links retain their exact workspace-scoped item. Missing questions/workspaces block starting rather than substituting another target. Lab and note-review opening limitations above remain deliberate, visible prerequisites.

The cumulative frontend patch and SHA-256 manifest are `.sync/codex-dsa-debrief-ui-completion.patch` and `.sync/codex-dsa-debrief-ui-completion.files.json`, based on `f8bc576`. The checkout advanced externally again while packaging: `f8bc576` adds a separate IDE-link feature, without changing the DSA/debrief route/service files or web source. The real contract fixtures and 52 backend checks remain explicitly tied to `e070107`; IDE-link implementation/evaluation is outside this UI task. They include prior uncommitted frontend work and must be applied alone to the named base; do not stack earlier cumulative patches. The package excludes backend source, data and `.gitignore`.

The cumulative patch passed `git apply --check` against a clean archive of its `f8bc576` base. Seven DSA/debrief read routes also passed a latest-base FastAPI smoke check with a temporary database and demo mode. This confirms route registration on the newer source, not a live deployment or browser render.

Owner-requested continuation closes the lab-runner gap. Latest combined frontend verification is **429/429 across91files**, with17additional isolated backend lab checks. The newer cumulative DSA/debrief/labs package replaces the earlier package described above. Original note-review deep links still need note-ID metadata.

Latest continuation closes original-note-review links with additive read metadata. Current combined checks: 445 frontend tests / 93 files, 112 isolated relevant backend tests; current connected package includes that explicitly scoped backend projection and test, superseding the earlier frontend-only package boundary. Browser/device QA remains unverified.
