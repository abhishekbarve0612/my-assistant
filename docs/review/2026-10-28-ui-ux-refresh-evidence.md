# UI/UX refresh evidence — 28 October 2026

Branch: `codex/ui-ux-refresh`. Original base: `7fd9f15`. Owner-approved design: `docs/superpowers/specs/2026-10-28-ui-ux-refresh-design.md`. Status: implementation and independent review completed; required fixes verified by regressions and the complete frontend suite. Kept on the isolated branch for owner review.

## User-visible changes

- Grouped Your day / Learning / Practice navigation retains all destinations, workspace links, Inbox count and active-route state. Studio keeps its horizontal masthead.
- Learning activities leads with an explicit workspace choice and one prerequisite message. Setup links stay scoped and never start a session. A blue context surface and labeled sage/blue/amber/teal/olive activity accents add color while preserving the eight preset identities and existing primary actions.
- Today uses compact empty plans, distinguishes saved bookmarks from workspace shortcuts, names failed suggestion/bookmark reads and links to the matching suggestion. Accepting retains visible confirmation/focus and refreshes plans without discarding a minutes edit or automatically scheduling the task.
- Material promotes Add material and keeps New note canonical. The existing source form opens with focus and no submission. Empty guidance waits for confirmed data; global Library remains note-centered and links to workspace Material. Source and note drafts stay mounted/recoverable.
- Conversation uses a stable title row and wrapping controls, with the existing transcript, composer, Focus behavior, settings and session tools.

## Automated evidence

| Check | Recorded result |
| --- | --- |
| Clean baseline | 602 tests, 136 files passed. |
| Today behavior regressions | Read/retry, partial bookmark failure, matching anchor, acceptance not scheduling and retained minutes input reproduced RED, then passed GREEN. |
| Browser-discovered Today follow-through | Accepted-card focus and absent-bookmark heading reproduced as two failures; corrected. Today/debrief checks 42/42 pass. |
| Navigation/activity/contrast | 24/24 focused checks pass; category ink/body/focus contrast checked in all sixteen preset/mode combinations. |
| Library/source workflows | 41/41 pass, including new reveal/focus, no automatic import, unknown/error source state and retained draft regressions. |
| Theme/workspace/conversation/session checks | 161/161 pass, including existing identity, Focus and lifecycle-lock coverage. |
| Final full suite | 614 tests, 139 files passed in 79.46s after the review fixes. `NODE_OPTIONS=--no-experimental-webstorage npm --prefix web test -- --run --maxWorkers=2`. |
| TypeScript/production build | Passed. Entry 506.56kB / 148.90kB gzip; Vite reports its >500kB chunk warning. No measured runtime performance claim. |
| Strict premium UI audit | Zero findings. Used stdout-only output after the first attempt could not write its default report in the restricted worktree. |
| Whitespace | `git diff --check` clean at implementation checkpoints. |

## Independent review and corrections

A fresh read-only reviewer inspected `7fd9f15..5989591` against the design and plan. The first dispatch failed at model capacity; its retry completed. It confirmed two Important races by executing the actual component/hook: a delayed background response could replace a confirmed minutes save, and a read started during acceptance could restore the suggestion's old actionable state. It also noted that a retry prematurely cleared the failed/stale guard. No additional material source findings or declined-to-judge items were reported; the reviewer did not repeat the browser matrix.

One regression-driven fix pass reproduced four failures: accepted and dropped suggestions being restored, saved 45 minutes reverting to 30, and a pending retry allowing a stale transition. The read/write coordinators now invalidate older reads, queue refreshes across writes, reconcile freshly and preserve this visit's confirmation/focus. Pending suggestion reads remain unavailable until confirmed; errors clear only on successful reads. A confirmed plan is published before its optional task-list refresh, so a later task-read failure cannot misreport the plan as unsaved. All four regressions passed GREEN; the combined Today/debrief suite passed 46/46, followed by the final 614-test full suite. The retry guard was resolved within the same coordinator change; no minor item is deferred. This is the recorded independent review plus regression verification, not a claim of a second post-fix independent review.

## Browser evidence

Only `http://127.0.0.1:5186` was changed/tested. It uses disposable in-memory demo records, with independent origin storage. The original view at port 5184 was not navigated to a replacement, rebuilt or restarted.

- Learning activity screen: 1440×900 and 375×740, every preset in Light and Dark (32 rendered geometry states), no horizontal main overflow. Explicitly selected Distributed systems and verified the scoped setup links appeared without starting work.
- Phone navigation: visible groups and all routes, scrollable sheet. The desktop Studio masthead remained reachable during theme checks.
- Today: changed Interview prep's minutes draft to 17, followed Distributed systems' See suggestions link, observed heading focus, accepted the task and observed the same minutes input/value retained. The task remained outside the plan with Fit into today available. After the focus correction, confirmation stayed in the Accepted card and its heading retained focus.
- Conversation: typed an unsent synthetic draft; entered/exited Focus, switched to Material and returned, opened/closed Thread settings, and changed screen size. At320×640,375×740,768×900 and1440×900 the composer bottom matched the viewport bottom and main horizontal overflow was zero. Normal-mode transcript heights were89,251,405 and562px respectively; at 375px Focus provided453px.
- Phone chat/Today: all sixteen preset/mode combinations at 375×740 retained the unsent draft, an in-bounds composer and no horizontal main overflow. These are geometry/state checks, not an exhaustive visual or assistive-technology certification.
- Material: at 320px, Add material focused Public page URL with its 44px input at187px below the viewport top. No import/upload was submitted. Pasted a synthetic source draft, opened New note, wrote a synthetic note draft and used Cancel/Resume. Both drafts remained available. The existing chat draft survived the tab changes.
- Captured browser warning/error logs were empty after the final fresh load and Today confirmation check. During development, changing the custom hook's state layout caused a hot-update hook-order error; reloading the isolated preview cleared it. The completed source did not reproduce the error after a fresh load.

Temporary evidence files: `/tmp/assistant-ui-ux-learn-desktop.png`, `/tmp/assistant-ui-ux-learn-phone.png`, `/tmp/assistant-ui-ux-today-phone.png`, `/tmp/assistant-ui-ux-theme-matrix.json`, `/tmp/assistant-ui-ux-workflow-matrix.json`. They are local review captures, not shipped application assets.

## Visual-reference workflow

The owner explicitly approved sending the isolated demo preview to 12ui after automatic approval review initially blocked that transmission. No hosted design request preceded that approval. Four candidates were generated and A selected. Its blue workspace panel, quiet activity accents and card proportions informed the implementation.

Export collection suffered network failures. The original LayerDoc was recovered; local target-based alignment and postimplementation closeout completed without a new purchase. The final closeout kit is `/tmp/assistant-ui-ux-closeout` (selector-coverage gate passed). The application retains the approved shorter copy, canonical self-hosted fonts/vector icons, explicit selection and all eight themes rather than adopting the reference's repeated help, Inter font or raster icon/logo substitutions. The reference is not a pixel-perfect contract for every preset.

The tool's original spend ledger reported the following exact identities:

| Identity | Stage | Recorded ceiling |
| --- | --- | --- |
| `crt-da25b818f1b6b1af4780cad56229aada4ea9e9b3` | Four-candidate draft | $0.12 |
| `e9c823df-810c-4f0e-8f7c-cfd741ebbb91` | Conversion | $0.55 |
| `a3811c65-d37b-4531-a67f-32366899009e` | Linked export/conversion identity reported as unattributed by kit | No ceiling attributed by kit |

Read-only account spend queries returned all three as sponsored with zero recorded charged microdollars. Conversion cost evidence is `legacy_unknown`; the draft's is `provider_reported`. This reports the returned charge records, not a guarantee about unsettled billing. Local alignment/closeout kits recorded no purchases. Raw account evidence stays in `/tmp/assistant-ui-ux-design-spend.json` and `/tmp/assistant-ui-ux-design-extra-spend.json`.

## Soft-color follow-up

The owner preferred the fuller pastel surfaces in reference images B and D. Activity cards now carry their category color across the complete surface, with a slightly deeper related fill for buttons and icon tiles and matching readable ink. Vellum and Atelier retain their ruled geometry with these soft fills. No interaction or route changed.

Verification for this color-only follow-up: all 19 existing contrast/activity checks passed, including the added button-label/focus contrast assertions in all sixteen preset/mode combinations; production build passed with the same existing bundle warning. At 375×740, all sixteen rendered theme/mode states retained filled cards, five scoped action links and zero horizontal main overflow. The owner's Grid/Light appearance was restored after the check. Updated captures: `/tmp/assistant-pastel-desktop.jpg`, `/tmp/assistant-pastel-phone.jpg`; state evidence: `/tmp/assistant-pastel-matrix.json`. The earlier 614-test result above belongs to the preceding behavior implementation; the full suite was not rerun for this color-only change.

## Isolation and limits

CodeGraph was initialized in this worktree with owner approval: 865 files. No index or data in the original checkout was rebuilt. Existing frontend dependencies are reused through an ignored directory link; no dependency was installed. The branch's ignore rule accepts both a dependency folder and link.

No backend source/API contract, original reference checkout, owner record, paid model session, external message, merge, push or deployment was changed by this UI implementation. Hosted visual references above were explicitly authorized separately. Physical keyboards, microphone/audio, screen readers, actual browser zoom and exhaustive populated workflows remain unverified. The entry-bundle warning remains a performance follow-up; no runtime regression was measured.
