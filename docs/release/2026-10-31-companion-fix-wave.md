# Companion final correction wave

Date: 31 October 2026. Base: `ad19dec788ea341ba3eb9307299882624685ee3d`. This is the single correction wave for the [whole-branch review](../review/2026-10-30-companion-whole-branch-review.md). The implementation helper hit an account usage limit before making edits; the coordinator implemented the wave inline. Independent correction review remains a separate gate.

## Corrections

| Finding | Changed behavior |
| --- | --- |
| I1 | Each streamed tutor text delta conservatively records possible answer exposure for open activities before showing it. An internal run marker survives generated response-schema replacement. The variant/fingerprint ledger retains uncertainty across runs. Unknown assistance cannot become independent or delayed evidence. Controlled authored attempts without intervening help still earn their existing bounded evidence. |
| I2 | Global starters bind only through a narrow reviewed topic-title mapping. Other starters remain usable as separate practice and have no lesson checkpoint or topic credit. Synthetic queue journeys and the contract exporter now explicitly use a Queues topic instead of falsely attributing FIFO practice to Big-O. |
| I3 | Assistance selection requires existing rule/model feedback and excludes disputed feedback, matching the summary's eligibility boundary. Disputed latest success cannot reduce assistance. |
| I4 | Source invalidation returns affected activity/attempt/feedback identities to transitive cleanup. Linked boards, events, overlays and receipt snapshots are invalidated; generated prompt/feedback/rubric and repair proposals are removed. Actual owner answer text remains, labeled submitted work rather than reviewed evidence. |
| I5 | Check-in stop/pain/illness/tired statements create existing goal-scoped wellbeing signals inside the same transaction and receipt. Personal context and scheduler suppression consume them. Other goals remain unaffected; explicit resume retains existing care windows. |
| I6 | All new learning mutation panels release definitively rejected commands while keeping editable writing. Uncertain sends keep immutable payload/request IDs. Stuck help has a read-only reload action. Activity/board/mission revision conflicts retain explicit reload controls. |
| I7 | A preparing activity initializes an ordering/diagram response when its immutable ready format arrives. An existing real answer or uncertain command remains intact. |
| I8 | Activity queue rows and the state they consume now commit together via the existing transactional enqueue helper. Reads/actions reconcile terminal jobs into a teach-back or saved-answer self-review fallback without redispatch or a new model call. |
| I9 | Finished/ended rehearsals offer an explicit queued AI-feedback request and cancellation. The existing structured policy/budget/reservation path validates the actual owner message ID and exact quote, bounds transcript excerpts, respects listening mode, and revalidates before publication. Revision/cancellation/deletion guards reject stale results. Immediate free finish/end remains available; no external tools/actions are exposed. |
| I10 | Drawing labels retain a one-to-one logical-pixel scale inside a bounded, keyboard-focusable local scroll region. Bounds follow currently visible nodes to avoid a large empty origin. The equivalent native text path remains. |

The three minor findings are also addressed: replay hides later SVG elements while retaining exposure/history; skim renders a native text equivalent of the stored diagram, a content-free unavailable-overlay marker and explicit missing-question notice; accepted activity changes refresh assistance with an obsolete-response guard.

## Regression evidence

Before corrections, `tests/test_companion_review_regressions.py` reproduced seven failures in 2.45s, the UI recovery file reproduced three failures, and the optional feedback tests reproduced three missing-feature failures. Scratch reviewer tests asserted the bad behavior; repository regressions invert those expectations.

After corrections:

- The backend review/debrief regression files passed **21 tests in 5.43s**, including HTTP stop/care scoping and retries, explicit feedback/cancel HTTP replay, removed quote refusal, cancelled late publication, actual scripted paid-policy reservation/settlement, no-model fallback, terminal activity jobs and prose uncertainty. The scripted provider is local; no external provider was called.
- Full backend suite: **1,282 passed, 2 skipped in 163.03s** (`/tmp/companion-corrections-backend-final.log`). Two later-added HTTP regressions are included in the focused 21-test run above. An earlier restricted run had local socket fixture errors and two outdated policy inventory assertions; these were corrected/re-run, not counted as passing.
- Full web suite: **640 passed / 145 files in 48.48s** before two additional UI regression cases; the feedback/board files then passed **7 tests**. Final web rerun and correction review are recorded in the delivery evidence.
- Typecheck and production build passed; the existing large-chunk build warning remains. Strict UI audit: zero findings.
- Frozen demo feel suite: **22/22 passed**. Human judgment items remain live-only. Synthetic backup/restore drill passed.

All commands explicitly used this checkout's Python sources, Node 24, demo configuration and disposable data. Socket-based tests required permission to bind local fixture servers. Companion-changed Python lint is checked separately; the 60 pre-existing repository lint findings remain unrelated open debt.

## Remaining acceptance boundaries

Actual live teaching/coaching quality, next-day unaided transfer, provider latency and cost require a separately authorized numeric provider budget and human observation. These results establish software mechanics, not learning benefit or medical outcomes. New capability flags remain default false. No merge, push, publication, external communication, or reference-checkout modification was performed.

## Browser-discovered route correction in the same wave

Actual rehearsal creation reached the missing-page view because C4 used `/talk` while the application's canonical Talk URL is `/chat`. Launcher, saved rehearsal, continuation and return links now use `/chat`. The added launcher regression dispatches a real router navigation and checks `parseRoute` rather than mocking navigation: **1 failed / 4 passed before correction; 5 passed afterward**. This addendum was sent to the already-running scoped reviewer before its verdict; it extends the same correction wave.

A final browser console read identified duplicate sibling keys for StuckPanel and VisualLearningPanel (both used the thread ID). Their keys now carry distinct `stuck:`/`visual:` prefixes, preserving each panel's thread identity without React's duplicate-key warning. This is included in the same scoped review addendum.
