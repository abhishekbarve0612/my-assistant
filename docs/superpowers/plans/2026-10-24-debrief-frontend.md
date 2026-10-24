# Daily debrief frontend

The owner requested the DSA and auditor interfaces together. The approved Daily debrief plan and section 13 of the agent-quality frontend handoff govern this integration. Backend source arrived at `e070107`. This extends the approved DSA UI preparation without introducing another application shell.

## Design

Today shows a compact, evidence-led debrief before the day plan. No record means no card. A writing record has a quiet status and bounded read-only polling. On narrow screens the first strength and finding appear first; Show all reveals the rest. Strength, repeat, weak/slipping, and improvement reuse the review palette and carry text labels. Clicking a line opens an accessible evidence sheet with its exact references, quotes, and available owning destinations. Missing/deleted evidence remains explicitly unavailable; never infer a session from a question ID.

Planned tasks stay in the existing day plan. Only card-only tasks are repeated in the debrief. Every task explains why, effort, finish condition, and smaller version. Not now drops only suggestions through the backend. That's not right explains that its evidence stops counting in future debriefs. Tone/task feedback reports the returned settings. Reads never initiate paid work; Look over today so far is explicit, after 17:00 in the owner's configured timezone, and has no tasks.

Settings hold enabled, write-after local time, tone, maximum tasks, and Telegram inclusion. Saving has explicit success and read-before-repeat recovery. Me's Look back section contains dated debrief history; historical evidence remains inspectable without silently generating a new debrief. Existing personal look-backs remain independent.

## Implementation and validation

- [x] Typed API and deterministic fake routes; non-replay writes.
- [x] Today card, evidence sheet, correction/dismissal/task/tone feedback, bounded polling and explicit owner run.
- [x] Settings and dated history integrated with existing navigation.
- [x] Regression tests for missing routes, source references, lost write responses, task placement, and settings recovery.
- [x] Independent review, typecheck, complete frontend suite, build and available UI checks. Record browser/device limitations accurately.

No backend, original application checkout, owner data, live provider evaluation, deployment, or publication is part of this work.

Verified: 416 frontend tests across89 files, 52 isolated backend tests, typecheck/build, strict staticaudit0 and diffcheck. Independent review findings fixed and statically rechecked. Remaining lab-runner and note-review destination prerequisites are explicit in the handoff; preview listener failure leaves browser/device QA unverified.

## Owner-requested continuation: scenario labs

Continue closes the lab-runner gap identified in the handoff. The existing lab API supplies the catalog, parameter limits, presets, predictable numeric outputs and computed runs. Extend workspace Practice with a separately loaded lab panel at `?lab={id}`. Debrief/day-plan lab tasks preserve workspace/lab identity; evidence opens the exact stored run when it is available in the bounded history.

Use the existing theme, fields, tables and buttons. Show assumptions, an optional numeric prediction before computation, server-computed outputs and verdicts, and the latest 200 lab runs filtered to the current workspace. No automatic run, model work, client-side scientific calculation or backend change. Preserve parameter/prediction drafts. An uncertain run seals the original request ID and payload across navigation; retry that exact receipt before allowing another run. Clearly label historical results and keep them separate from editable parameters.

- [x] Add typed lab API, real isolated contract fixture and deterministic fake routes.
- [x] Add the lab panel, validation, drafts, explicit runs, receipt recovery and stored results.
- [x] Connect debrief/day-plan tasks and exact evidence-run links.
- [x] Test lost responses, remount recovery, workspace changes, invalid input, presets and old result labels; obtain independent review and run final checks.

Browser continuation check: an ephemeral `127.0.0.1` preview listener still fails with `EPERM`; the Browser skill is available but its associated runtime tool is not exposed. Browser/device correctness remains unclaimed. Note-review deep links still require backend destination metadata and are outside this frontend-only continuation.

Continuation verified: 429 frontend tests /91files, 17 isolated backend lab tests, passing typecheck/build, static audit0 and independent review confirmations. See `docs/build/2026-10-24-codex-labs-ui.md`. Browser limitations and note-review metadata prerequisite remain explicit.

## Owner-requested continuation: original note-review links

The next continuation closes the final evidence destination gap. Add only `note_id` and `review_id` to existing note-review evidence entries, from the same owner/workspace-filtered SQL row. This is a narrow exception to the earlier frontend-only boundary: the read projection supplies IDs the UI cannot safely invent. No schema, evidence selection/pattern rule, mutation route or model behavior changes.

Link a cited mark to `/library/notes/{note}?review={review}&mark={mark}`. The saved-review panel selects that exact review, including an older review, and focuses the cited mark after loading. It must never fall back to a newer/different review when the citation is missing or mismatched. Normal unlinked note reading retains its existing latest-review behavior. Manual saved-review selection updates the URL. Old server responses without metadata keep the existing explicit fallback.

- [x] Independently check this additive contract/navigation design before implementation.
- [x] Reproduce backend metadata and frontend exact-review/mark failures; implement the scoped bridge.
- [x] Test old reviews, missing/mismatched citations, stale reads after navigation, mark focus and no generated review on GET.
- [x] Independent implementation review; temporary-database backend checks, frontend suite/build/static audit and updated handoff/package.

Preserve all existing edits, original applications and owner data. No index write, merge, live call, deployment or publication. Browser/device QA remains unverified while the preview listener is unavailable.

Note-review continuation verified: 445 frontend tests /93files, 112 isolated relevant backend tests, typecheck/build, Ruff, audit0 and independent design/implementation review confirmations. The only backend change is additive read metadata; see `docs/build/2026-10-24-codex-note-review-ui.md`.

Note-review delivery complete: current-base `d3a68cc` backend recheck passed all 112 relevant tests; cumulative patch application and all 188 file hashes verified. Browser/device QA remains explicitly unverified.
