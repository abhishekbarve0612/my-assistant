# Companion evolution — scoped correction review

31 October 2026. **Scoped verdict: corrections accepted.** All ten Important findings and all three minor findings from the independent whole-branch review are addressed. No residual Critical or Important finding, or new blocking regression, was identified in the inspected correction paths. This closes the code-correction gate; it does not close the separately recorded live teaching-quality, cost, browser-delivery or repository-baseline gates.

## Scope and method

This is exactly one scoped correction re-review against [the original whole-branch review](2026-10-30-companion-whole-branch-review.md), using [the correction-wave report](../release/2026-10-31-companion-fix-wave.md). Immutable range: `ad19dec788ea341ba3eb9307299882624685ee3d` → **`f87215c5766c922ec9c41be17a8162018aa843a3`**. The primary correction commit is `0ebc5aec5fb3ab0f3277be4edab26a62ca41c681`; the rehearsal route addendum is `1dbd456ded989016d6016b140e8613fbc53ce7f9`; the final commit adds distinct panel keys.

The 204 KB package `/private/tmp/companion-final-correction-review.diff` was read in sequential passes, followed by `/private/tmp/companion-correction-route-addendum.diff`. Where tool output was truncated, the affected named current files were read directly. This pass checked I1–I10 and the three minors, plus new breakage in those corrections and the supplied browser addenda; it did not restart the whole-branch review. CodeGraph was used for the job-publication boundary. Source, tests, index, branches and HEAD were not changed by this reviewer. The original voice checkout and owner data were not accessed.

## Evidence

Independently rerun against the corrected source:

- `tests/test_companion_review_regressions.py` and `tests/test_rehearsal_debrief.py`: **21 passed in 7.37 seconds**. These use disposable data, demo configuration and local scripted responses. The policy/accounting case exercises the real reservation/settlement path without an external provider.
- `ReviewRecovery.test.tsx`, `TeachingBoard.test.tsx` and `CommunicationRehearsal.test.tsx`: **11 passed across three files in 2.29 seconds**, including the actual navigation/route-parser regression.
- Inspected `docs/release/screens/companion-360-drawing-after.png`: the previously tiny Browser/request labels now retain readable size within the local drawing viewport.

Commands:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/my-assistant-companion-resume/src UV_CACHE_DIR=/tmp/companion-uv-cache uv run --no-sync pytest -q -p no:cacheprovider tests/test_companion_review_regressions.py tests/test_rehearsal_debrief.py
PATH=/Users/abhishekbarve/.nvm/versions/node/v24.13.0/bin:$PATH ./node_modules/.bin/vitest run src/features/learning/ReviewRecovery.test.tsx src/features/learning/TeachingBoard.test.tsx src/features/me/CommunicationRehearsal.test.tsx
```

The first command ran at the checkout root; the second ran in `web`, both at the route-addendum HEAD. The later two-key-only source diff was read directly. No full suite or external/model call was repeated by this reviewer. Coordinator-provided evidence remains separately attributed: full backend 1,282 passed/2 skipped; the subsequent focused 21-test run includes two later HTTP cases; full web at the route HEAD 643 passed/145 files; after the key addendum, focused learning/rehearsal 16 passed and typecheck passed. Build/strict audit/demo/backup evidence is in the delivery records. The coordinator's full checks and browser acceptance are not represented as independently rerun here.

## Strengths

- The exposure correction is enforced before streamed text reaches the owner, including partial replies, rather than relying on prompt compliance. Unknown assistance is excluded from delayed as well as independent evidence.
- Queue visibility and activity state now share a transaction. Terminal recovery reads do not create new jobs or paid calls.
- Erasure propagates affected identities through the existing lifecycle and receipt machinery while preserving the owner's answer. It removes automatic assessment text from the legacy attempt read surface as well as the new activity view.
- Optional rehearsal feedback is explicit, separately cancellable, bounded to actual simulation dialogue, budgeted through the existing policy path, and validated again at publication. Free immediate finish remains usable.
- Rejected-command recovery preserves writing, while uncertain requests retain their sealed payload and identity. The visual correction preserves keyboard/text alternatives and exposure history.

## Original finding dispositions

All locations below refer to current files under `/private/tmp/my-assistant-companion-resume`. Backend paths abbreviated as `learning/`, `mentor/` or `lifecycle/` are beneath `src/assistant/`; UI component filenames are in the named `web/src/features/` area.

| Finding | Disposition | Current implementation and evidence |
| --- | --- | --- |
| **I1 — ordinary prose counted as independent** | **Addressed** | `src/assistant/conversations/service.py:549` records possible exposure in the text-event transaction. `learning/activities.py:39` records both the variant/fingerprint exposure and a run marker; `:328` reapplies that marker after response-schema replacement and classifies prose-only exposure as unknown. `learning/evidence.py:184` excludes unknown work from later evidence promotion. Focused tests cover direct and paraphrased prose and an exposed variant restarted two days later. Controlled deterministic submission still follows the existing independent branch when no exposure exists. |
| **I2 — unrelated starter certifies lesson** | **Addressed** | `learning/activities.py:81` checks the supplied topic and only retains it through `activity_catalog.py:94`'s narrow reviewed title mapping. `activities.py:177` only attaches a topic-bearing run to Learn. The regression opens TCP practice during a Big-O check and proves no topic/checkpoint binding, no independent Big-O evidence, and rejected lesson completion. Synthetic queue fixtures were corrected to say Queues. |
| **I3 — disputed grade reduces assistance** | **Addressed** | `learning/assistance.py:22` requires actual rule/model feedback and excludes disputed feedback before choosing a branch. The focused dispute regression yields neutral choice and no independent claim. The same filtered row drives guided-success suggestions, so a disputed guided answer cannot supply that basis either. |
| **I4 — source-derived drawing/assessment survives deletion** | **Addressed** | `learning/invalidation.py:17` returns affected run/attempt/feedback identities, deletes automatic feedback and repair proposals, replaces generated prompts and removes activity events. `lifecycle/deletion.py:165` propagates those identities to overlays, boards, missions and receipt scrubbing. `learning/boards/service.py:215` invalidates an activity-linked board without requiring duplicate direct source references. Regressions cover linked board/receipt removal and legacy attempt reads after completed assessment; actual owner answer text survives as submitted work. |
| **I5 — habit check-in care report ignored** | **Addressed** | `mentor/habits.py:348` records bounded stop/pain/illness/tired matches as existing goal-scoped wellbeing signals in the check-in transaction. `:89` consumes them for support; `:521` includes the owner's report in context. Service and HTTP regressions verify suppression, one signal set on retry, isolation from another goal and explicit later resume. This is conservative care routing, not a clinical interpretation of arbitrary language. |
| **I6 — definitive rejection seals an unusable draft** | **Addressed** | `web/src/api/errors.ts:22` distinguishes definitive 4xx refusal from uncertain transport/server outcomes. `ActivityPanel.tsx:43`, `StuckPanel.tsx:25`, and the board/mission/create panels release rejected commands without discarding writing. Stuck help has a read-only reload at `StuckPanel.tsx:46`; existing revision reloads remain. The focused UI tests verify editable diagram fields with text preserved after 400 and usable stuck controls after 409/state refresh. |
| **I7 — ready generated ordering renders no items** | **Addressed** | `ActivityPanel.tsx:20` initializes the new ready order/diagram answer shape only when the stored answer is of the wrong type, and skips pending commands. Polling keeps the same run identity. The preparing-to-ready order regression now renders both items and the submit action. Existing arrays/diagram objects and sealed uncertain answers are retained. |
| **I8 — cancelled work/enqueue race waits forever** | **Addressed** | `learning/activity_jobs.py:20` uses transactional `queue_in` with the corresponding preparing/pending update. `:57` reconciles terminal jobs to ready fallback or saved-answer self-review; `activities.py:214` and `:230` invoke it on read/action. Regressions verify worker-visible preparing state, cancellation of generation and grading, failure/needs-reconciliation, and fallback after a service restart without extra attempts. Shared job finish/lease checks continue to prevent late publication. |
| **I9 — no useful optional rehearsal debrief** | **Addressed** | `mentor/rehearsals.py:258` provides idempotent explicit feedback requests and `:318` cancellation. `rehearsal_jobs.py:41` bounds the actual transcript, uses the budgeted policy, and `:86` revalidates exact owner quotations before publication. `rehearsal_feedback.py:24` rejects fabricated quotes and action suggestions in listening mode. Routes are present at `coaching_routes.py:148`; `CommunicationRehearsal.tsx:44` polls pending feedback and `:70` offers request/cancel controls. Tests cover actual scripted policy/accounting, repeat HTTP requests, no-model fallback, cancellation, late publication and removed quotes. Live output quality remains unjudged. |
| **I10 — small-phone drawing unreadable** | **Addressed** | `TeachingBoard.tsx:28` computes bounds for current visible objects; `:40` puts a fixed-logical-scale SVG in a focusable local scroll region. `learning-companion.css:19` bounds overflow and retains 20px labels instead of shrinking the 1,260-unit scene into the phone width. The supplied 360px after screenshot confirms legibility; native text controls remain. Full browser acceptance is still independently recorded by the coordinator. |
| **Minor 1 — replay retains later visual objects** | **Addressed** | `TeachingBoard.tsx:28,42,44` filters presentation by the current step's visible IDs while retaining the server's cumulative exposure and owner marks. The board regression verifies the later Server object disappears from the SVG on replay and the saved description remains available. |
| **Minor 2 — skim omits available diagram/unavailable marker** | **Addressed** | `NoteLearningPanel.tsx:24` renders diagram nodes/connections as a native text equivalent and explicitly identifies a missing checked question. `:25` gives a content-free unavailable teaching-mark notice. Rendering remains text-based. This closure is based on the checked source path, not a new browser run. |
| **Minor 3 — direct answers leave assistance stale** | **Addressed** | `LearningCompanionPanel.tsx:29` fences suggestion responses by generation; `:42` refreshes the no-call suggestion on accepted activity changes using the bound activity or current lesson topic. An obsolete suggestion response cannot overwrite a newer refresh. |

## Browser addenda in this same review

The route addendum fixes an existing C4 path discovered during actual browser acceptance: all rehearsal launch, saved-item, continuation and return links use canonical `/chat` (`CommunicationRehearsal.tsx:22,26,52,63,66`). The new launcher test dispatches real navigation and checks `parseRoute`, rather than only accepting a mocked navigation call. It passed in the independent 11-test UI run. The coordinator additionally reports successful creation, reply, finish and feedback request/cancel on the real demo backend; this reviewer did not operate that browser session.

The final `/private/tmp/companion-correction-key-addendum.diff` gives StuckPanel and VisualLearningPanel distinct `stuck:`/`visual:` key prefixes (`LearningCompanionPanel.tsx:53,57`). Their thread identity remains stable, and their sibling identities no longer collide. This trivial source adjustment introduces no new schema or behavior path requiring a repeated broad suite. Final HEAD was independently rechecked as `f87215c5766c922ec9c41be17a8162018aa843a3`; no uncommitted runtime-source or test changes remained. Documentation, screenshots and local dependency/QA artifacts being managed by the coordinator were left untouched.

## Issues and recommendations

**Critical:** none identified in this scoped re-review.

**Important:** none remaining from I1–I10; no new Important correction regression identified.

**Minor:** all three original minor findings addressed. Some regression test titles still describe the former failure rather than the asserted corrected behavior; this is non-blocking naming polish and does not weaken their assertions.

Keep the original review as the historical record and use this report to close its correction findings. Preserve the default-off feature settings and the explicit distinction between tested software mechanics and unmeasured teaching/coaching benefit. No second implementation wave or expanded review is requested by this report.

## Declined to judge

- Live teaching accuracy, usefulness, retention, burden and next-day unaided transfer: no numeric provider budget or human study was authorized.
- Live rehearsal realism, emotional helpfulness, intensity calibration or the semantic quality of a grounded observation: scripted validation and exact quotation cannot establish those outcomes.
- Actual provider latency, billed affordability and interruption timing on a real external request: only the existing accounting path with a local scripted provider was exercised.
- Final browser acceptance across every required width/theme/mode, focus/voice ownership, reduced motion and maximum-scene interaction latency: the coordinator owns that ongoing evidence; this pass inspected the supplied 360px image and UI source/tests only.
- Complete fidelity of the fake browser service: it remains an explicitly limited preview; production rules were checked against backend source and tests.
- Repeating unrelated full suites, all original branch paths or an exhaustive security/scale/platform audit: this assignment authorized exactly one correction-only re-review. The original whole-branch coverage and limitations remain applicable outside the changed paths.
- Re-verifying external mission references or real-system execution claims: catalogs/reference content did not change in this correction scope.
- Arbitrary mission generation, executable simulations, freehand/vision grading and a separate asynchronous scene endpoint: outside the accepted initial scope or governed by the existing delivery ruling.
- Clinical diagnosis/treatment, actual counterpart predictions and sending communications to others: outside general opt-in coaching and simulation; none was exercised.
- Erasure of independently retained exports/backups or owner-authored notes/messages: established retention boundaries remain intentional; I4 closure concerns active generated teaching records and receipt snapshots.
- Unrelated original-checkout voice work, reference application data, deployment, merging, publication and account/provider setup: expressly outside this read-only task.
- The pre-existing 60 lint findings in untouched files: reported repository debt, not made passing by this scoped acceptance.
- Final README, roadmap, browser checklist and delivery-document edits being prepared by the coordinator: not treated as completed by this source verdict; they must accurately preserve the remaining gates.

## Assessment

**Ready to merge, within the reviewed correction scope: Yes.** The correction paths now satisfy the original findings, and targeted backend/UI checks passed without a residual blocking defect. Actual merge/enablement and the remaining separately recorded acceptance gates still require their own completion; no live teaching-quality claim follows from this review.
