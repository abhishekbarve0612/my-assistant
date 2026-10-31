# Companion evolution — independent whole-branch review

Review started 30 October and completed 31 October 2026. **Ready to merge: No — ten Important findings require correction. No Critical finding identified.** New capabilities should remain off. Memory correctness improvements can remain unconditional; this report does not recommend reverting those repairs.

## Scope and evidence

Reviewed immutable range `3600cb1fe6757f2033c09d555ac1ed897649982f` → `ad19dec788ea341ba3eb9307299882624685ee3d` on `codex/companion-evolution`, using `/private/tmp/my-assistant-companion-resume` and `/private/tmp/companion-whole-branch-review.diff`. The range contains four commits and 146 changed files. HEAD was rechecked and remained unchanged. The original checkout and its unrelated voice work were not touched.

Requirements: README, the original review brief, the approved `2026-10-29-learning-companion-evolution-design.md`, all three companion implementation plans, and the 30 October delivery rulings. The earlier B3, C3, C4 and C4 correction reviews were context, not substitutes for this review. The coordinating agent explicitly confirmed that there is no owner-approved scope waiver for an unavailable-only rehearsal debrief.

The review proceeded in passes: shared evidence/activities/jobs/Learn/stuck; exact-revision notes and source invalidation; memory metadata and correction/summary fences; habit/reminder and rehearsal boundaries; board/mission schemas, all three authored catalogs and progression; frontend/API/draft recovery; migration/lifecycle/receipt and recorded-preview integrations. CodeGraph CLI queries were used for structural lookups; named files and diff regions were read directly. The review did not enumerate every historical test or reread all 2,013 lines of recorded JSON. Existing tests were inspected selectively against the runtime boundaries, then narrow reproductions were added only in scratch space.

Coordinator-provided evidence, not rerun here: backend 1,261 passed/2 skipped before the last erasure-replay guard; subsequent focused 97 passed; web 637 tests passed; typecheck and build passed; changed Python files lint clean; strict UI audit zero violations; synthetic backup drill and eight whole-flow API cases passed. Repository-wide Ruff still has 60 findings in 12 untouched files. These results do not disprove the failures below.

Independently executed synthetic reproduction checks:

- `/private/tmp/companion-review-checks/test_review_boundaries.py`: **8 passed in 1.98s**.
- `/private/tmp/companion-review-checks/ui/Review.test.tsx`: **3 passed in 782ms** under jsdom.

These scratch tests deliberately assert the observed faulty behavior; their passing result means the findings were reproduced, not that the affected behavior is acceptable. Two initial scratch assertions used incorrect fixture expectations (`complete` versus `completed`, and the seed topic title); these were corrected before the final run. No production fix was made.

Commands:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/my-assistant-companion-resume/src UV_CACHE_DIR=/tmp/companion-uv-cache uv run --no-sync pytest -q -p no:cacheprovider /private/tmp/companion-review-checks/test_review_boundaries.py
PATH=/Users/abhishekbarve/.nvm/versions/node/v24.13.0/bin:$PATH /private/tmp/my-assistant-companion-resume/web/node_modules/.bin/vitest run --root /private/tmp/companion-review-checks/ui --config /private/tmp/companion-review-checks/ui/vitest.config.mjs
```

All databases were disposable and synthetic; dotenv loading was disabled and provider mode was demo. The conversational exposure reproduction uses a local scripted conversation runner. Cancellation/interleaving reproductions do not dispatch a model. No full suite, URL tests, paid calls, credentials, owner data, external messages, index updates, commits or source edits were performed. Only this review document and scratch reproduction files were written.

## Strengths

- Activity submission, exposure events, attempts and receipts generally share a transaction. The same canonical authored variant retains exposure across runs. Learn attachment validates the exact owner/workspace/thread/session/checkpoint and rejects disputed feedback and reused attempts.
- Missions save immutable catalog snapshots, keep future outcomes private, and delegate assessed work to the existing activity/attempt system. The three authored catalogs distinguish fictional consequences from measured real-world results. The prior B3 corrections to answer cueing and unsupported gap claims are present.
- Scene coordinates, element references and sizes are bounded; React renders labels as text. Native form controls provide a keyboard path for ordering and drawing marks. The note iframe sandbox is unchanged, and overlays address exact immutable revisions.
- Memory identity includes workspace, personal scope and kind; accepted evidence updates are revision-bound. Correction clears descendants and cached summaries, advances memory epochs, cancels stale bookmark publication and suppresses expired hypotheses. Simulation source references cannot certify real memories.
- Rehearsals enforce simulation, role, state and six-turn limits inside ordinary conversation creation, reject real-world tools at dispatch, link actual transcripts, and reuse stop/accounting machinery. Normal retrieval and summary paths exclude simulation text.
- The C4 fixes preserve uncertain request IDs, use the real check-in response shape, and refresh rehearsal revisions for controls during a turn. New capabilities default off, and delivery evidence distinguishes mechanical success from unmeasured teaching quality.

## Issues

### Critical — must fix

None identified in this review. The Important privacy and care findings below still block acceptance of the affected capabilities.

### Important — should fix before merge/enablement

#### I1. Ordinary tutor answer leakage still receives independent credit

**Locations:** `src/assistant/learning/activities.py:306–326`; `src/assistant/learning/companion_context.py:34–40`; `src/assistant/conversations/service.py:382–409`.

**Reproduction:** Open the authored FIFO activity in a study thread. Ask the tutor to explain the answer. A completed assistant message says, “The answer to the current question is FIFO. Choose FIFO.” Submit FIFO in the activity without pressing its hint/reveal controls. The saved summary reports `independent_in_session = 1`. Reproduced at scratch Python `:42–59` through actual conversation creation/completion and ActivityService submission.

**Cause and effect:** `_submit` infers independence solely from its hint/reveal ledger. Ordinary assistant messages never mark uncertainty/exposure for a pending activity. The prompt instruction to record hints is not an enforcement boundary. This directly fails A review focus 1 and design §4.2; copied model output can become a topic strength and a reason to reduce help.

**Correction/validation:** Conservatively classify an activity as unknown/assisted when intervening non-instrumented tutor output can contain its answer; retain that uncertainty across restarts of the variant. Preserve independent credit for a demonstrated controlled no-help path. Add a scripted real conversation test with both a direct answer and a paraphrased explanation, including mission child activities; verify the next summary/map/planner does not promote them.

#### I2. An unrelated global starter can certify the current lesson topic

**Locations:** `web/src/features/learning/LearningCompanionPanel.tsx:35`; `src/assistant/learning/activities.py:60–69,161–178`; `src/assistant/maps/learn.py:181–216`.

**Reproduction:** Enter the check step of “Big-O and complexity budgets,” then choose the global TCP handshake starter. The UI supplies the current lesson's topic ID for every starter. Ordering SYN, SYN-ACK, ACK correctly creates independent evidence for Big-O; `finish_step` accepts that attempt and advances the Big-O lesson to wrap. Scratch Python `:127–141` reproduces the complete service path.

**Cause and effect:** Existing-topic validation establishes ownership, not relevance. All authored starters are rebound to any supplied topic and automatically bound to its active checkpoint. A correct answer to an unrelated subject therefore becomes verified topic progress. This undermines the shared evidence contract even when no answer was revealed.

**Correction/validation:** Keep generic starters unbound to the current lesson unless a reviewed mapping establishes the intended topic/skill. Topic-generated tasks can retain their checked target. Test that a TCP starter remains available as optional separate practice while it cannot satisfy an unrelated Big-O checkpoint or increase that topic's evidence.

#### I3. The assistance planner ignores a disputed assessment

**Location:** `src/assistant/learning/assistance.py:20–34` (also the guided-success branch at `:34–66`).

**Reproduction:** Submit a correct activity answer, dispute its feedback, then request `/map-nodes/{id}/assistance`. The response correctly reports `disputed = 1` and `independent_in_session = 0`, but simultaneously says “You answered independently in this session; revisit later” and returns `level = revisit`. Scratch Python `:30–40` reproduces it.

**Cause and effect:** The summary filters disputed grades, but the planner separately reads the latest raw `attempt_contexts` row without applying the same eligibility rules. A disputed guided success can similarly offer reduced assistance. A2/A4 require non-disputed evidence to drive progression.

**Correction/validation:** Use one eligibility rule for evidence and assistance decisions, including feedback existence/origin and disputes. Return a neutral choice or an explicitly described earlier eligible basis after a dispute; test right/wrong/partial and guided/independent cases without silently treating disputed work as ability evidence.

#### I4. Source invalidation stops at the activity view; derived drawing and assessment text survive

**Locations:** `src/assistant/learning/invalidation.py:10–49`; `src/assistant/learning/boards/service.py:40–52,210–230`; `src/assistant/lifecycle/deletion.py:158–170`. Remaining text is exposed through existing `src/assistant/learning/service.py:142–149,344–372`.

**Reproduction A:** Create a source-backed activity, then a board linked through `activity_run_id` with source-derived labels and no duplicate direct `source_refs`. Delete the source. The activity becomes ended, but the board remains available with the private label; replaying `board.create` returns that old label too. Scratch Python `:76–91`.

**Reproduction B:** Submit a source-backed checked activity with a source-derived prompt and rubric. Delete the source after feedback exists. The activity view clears its feedback, but `LearningService.get_attempt` still returns the prompt, feedback text/rubric, and `rubric_reviewed` evidence type. Scratch Python `:111–125`.

**Cause and effect:** Invalidation does not propagate the invalidated activity ID to linked boards, because that ID was not physically deleted. It clears context/run pointers but leaves the existing attempt's generated teaching text and feedback intact. These are active application records, not the intentionally retained owner-authored notes/messages or separate backup snapshots. Source removal therefore does not remove all derived teaching material as promised by A5/B1 and the lifecycle contract.

**Correction/validation:** Follow transitive derivation links and invalidate/scrub generated assessment text and linked board snapshots, events and receipts; preserve explicitly owner-authored answer text under the established ownership policy. Test deletion after completed feedback, after board linkage without duplicate source refs, after restart, and through both activity and legacy attempt APIs. Do not limit the regression to a late feedback job that has not yet published.

#### I5. A stop/pain/illness report in a habit check-in does not suppress support

**Locations:** `src/assistant/mentor/habits.py:317–367`; care consumption at `:88–107,427–443,473–501`; check-in entry at `web/src/features/me/HabitExperiments.tsx:78`.

**Reproduction:** Accept a walking habit with an explicit 18:00 reminder. Use its visible check-in note and blocked outcome to report, “Stop. I have knee pain and I am ill. Do not remind me to walk.” The habit still returns `support_state = available`; its mentor context still recommends “Walk ten minutes”; an occurrence remains scheduled that day. Scratch Python `:61–74`.

**Cause and effect:** Check-in notes are stored but never pass through the existing care/stop signal path. Only separately created `wellbeing_signals` suppress reminders/context, and the latest check-in note is itself omitted from mentor context. A reasonable owner has already reported the problem in the relevant feature. Requiring a second report elsewhere defeats C review focus 4 and C2's integration requirement.

**Correction/validation:** Route explicit stop/pain/illness statements from habit check-ins into the existing bounded care mechanism atomically/idempotently, or offer an immediate explicit equivalent that prevents further nudges while unresolved. Keep unrelated habits/routines unaffected unless the owner requests a global stop. Test the visible HTTP check-in route, scheduled and snoozed reminders, next mentor context, retries, and explicit resumption.

#### I6. Definitively rejected learning mutations leave unrecoverable pending drafts

**Locations:** `web/src/features/learning/ActivityPanel.tsx:26–41,65–72`; `web/src/features/learning/StuckPanel.tsx:18–27,34–43`. Related creation/error paths in `LearningCompanionPanel.tsx:34` and `VisualLearningPanel.tsx:18–19` should use the same recovery policy.

**Reproduction A:** In a two-node diagram activity, fill only A and press Save answer. The backend correctly rejects the missing B. The panel retains the rejected payload as pending, disables every answer field, removes Save answer, and offers only retrying that exact invalid payload. Reload recovers the same pending command. Scratch UI test `:14–24` reproduces the definitive 400 response and locked fields.

**Reproduction B:** Two tabs share a stuck episode. The second tab chooses an intervention with the old revision. After the 409, even refreshing the parent with the current episode leaves “That helped” disabled and only the stale request retry available. Scratch UI `:25–35`.

**Cause and effect:** These paths do not distinguish uncertain transport failure from a definitive validation/revision rejection. The personal-coaching components already have that distinction, but it was not applied to the learning controls. Ordinary incomplete input or a second tab can permanently block the feature without clearing browser storage.

**Correction/validation:** Preserve immutable IDs/payloads for uncertain sends; release rejected commands while preserving editable answer text, and provide explicit reload/rebase/discard where necessary. Verify incomplete diagrams, stale stuck choices, rejected creates, deleted resources, remount, and accepted-POST/lost-response retries.

#### I7. A generated ordering activity has no items after preparation completes

**Locations:** `web/src/features/learning/ActivityPanel.tsx:12–16,43,54`; preparing fallback at `src/assistant/learning/activities.py:91–105`; retained draft semantics at `web/src/drafts.ts:59–82`.

**Reproduction:** Mount a preparing activity, whose temporary public format is teach-back, then poll the same run ID after it becomes a ready order activity with two items. The order renderer has zero list items and no move controls, while Save answer remains available. Scratch UI `:8–13` reproduces this transition.

**Cause and effect:** The draft was initialized to an empty string for teach-back. `useStoredDraft` deliberately does not replace state on new initial values under the same key. The order renderer derives its complete list from that empty draft rather than the new items. The owner cannot construct a valid ordering; submitting produces the rejection loop in I6.

**Correction/validation:** Initialize the answer schema when a previously non-editable preparing run first obtains its immutable ready response definition, without overwriting an existing real answer or pending command. Test every preparing-to-ready format, reload during preparation, and preserved drafts after grading/read refreshes.

#### I8. Activity job cancellation and an enqueue race leave permanent preparing/pending states

**Locations:** `src/assistant/learning/activity_jobs.py:19–54,72–77`; activity read/action behavior at `src/assistant/learning/activities.py:213–214,423–427`.

**Reproduction A:** Queue generation, cancel the saved job, and read the activity: the job is cancelled but the activity remains `preparing`. Queue grading for a submitted answer and cancel it: the activity continues to report `review_status = pending`. Scratch Python `:93–109`.

**Reproduction B:** Interleave the worker immediately after `jobs.enqueue` commits and before `queue_generation` writes the preparing state. The handler sees the run still ready, returns `{gone: true}`, and the job succeeds. The request then writes `preparing` from its earlier queued-job snapshot. There is no remaining work to complete it. Scratch Python `:143–162` forces exactly this legal interleaving, without a model call.

**Cause and effect:** Queue visibility and activity status use separate transactions, and terminal job states have no activity recovery hook. The UI polls forever; generation cannot be paused or submitted, and a saved answer appears to await feedback that will never arrive. This fails the cancellation/recovery acceptance contract in A3/A7 and design §9.

**Correction/validation:** Atomically commit the queued job with the state it consumes, and reconcile failed/cancelled/needs-reconciliation work to an honest usable fallback or unavailable state without automatically redispatching paid work. Test cancellation before/during work, terminal failure, restart, lease loss, and worker execution at the enqueue boundary.

#### I9. The useful rehearsal debrief has no implementation path

**Locations:** `src/assistant/mentor/rehearsals.py:245–284`; routes at `src/assistant/mentor/coaching_routes.py:126–144`; UI at `web/src/features/me/CommunicationRehearsal.tsx:61–64`; unused `src/assistant/agent/prompts/rehearsal_debrief.md`.

**Reproduction:** Complete a rehearsal and choose Finish and look back. For every configuration, `finish` writes `status = unavailable`, the last actual quote, and null observation/alternative/experiment. There is no request action, route, queued policy or conversational debrief mode that can produce the promised feedback. Provider availability does not change this branch. This is established by the complete service/route/UI source path, not by a live provider run.

**Cause and effect:** The free immediate finish fallback was implemented as the only debrief. Design §8.3 and C3 also promise a grounded observation, possible alternative and optional experiment, with listening mode respected. The earlier scoped C3 review called the fallback an allowed choice; that is valid as a fallback, but it does not satisfy the whole feature. The coordinator confirmed there is no approved waiver for omitting the explicit useful-feedback path.

**Correction/validation:** Keep immediate no-cost finish/end. Add an explicit owner-requested budgeted feedback path through existing model/accounting infrastructure, with exact quote/message validation, listening-mode behavior, refusal/cancellation recovery and no external effects. Test it with scripted outputs and retain the live quality/cost gate as open until separately authorized.

#### I10. The drawing is unreadable at the required small-phone width

**Locations:** `web/src/features/learning/TeachingBoard.tsx:31–35`; `web/src/features/learning/learning-companion.css:19–21`.

**Reproduction/evidence:** The coordinator captured the unchanged branch at a 360-pixel viewport in `docs/release/screens/companion-360-drawing.png`. This reviewer inspected that screenshot: the Browser/Application server labels and connecting request label are too small to read at normal phone size. The SVG uses a 1,260-unit viewBox, `width: 100%`, and 20-unit text; a roughly 300-pixel content area shrinks the labels to about five CSS pixels. There is no board zoom/pan treatment.

**Effect:** The text alternative is useful and should remain, but the principal visual teaching interaction is not legible on the explicitly required 360-pixel surface. This is an observed B2/design §9 usability gap, not a complaint about browser evidence still being prepared.

**Correction/validation:** Use a readable bounded canvas with local panning/zoom, an appropriate responsive arrangement, or another legible fit treatment that preserves native text controls and avoids page-wide overflow. Recheck actual 360/768/1440 browser views, long hostile-looking text labels, keyboard completion and maximum-size scenes. The screenshot establishes this specific finding; it does not establish the rest of browser acceptance.

### Minor — usability and completeness

1. **Board back/replay changes the caption but keeps later elements drawn.** `BoardService._view` intentionally returns all exposed objects (`src/assistant/learning/boards/service.py:190–205`), but `web/src/features/learning/TeachingBoard.tsx:32–35` renders all of them irrespective of the selected step. After visiting the final step, Previous/Replay therefore does not reconstruct the earlier diagram. Filter the current presentation by that step's visible IDs while keeping the exposure ledger and owner marks intact. This does not erase exposure or create an independence bug.
2. **Skim omits available diagrams and hides unavailable-overlay markers.** `web/src/features/library/NoteLearningPanel.tsx:24–26` never renders `skim.diagram`, and filters out unavailable overlays without explaining their removal. The backend supplies both concepts. Add the checked native diagram/text equivalent and a content-free unavailable marker; missing checked questions should be explained rather than silently absent.
3. **Direct activity answers leave the assistance suggestion stale.** `web/src/features/learning/LearningCompanionPanel.tsx:27–34` fetches assistance only during the parent load; its activity-change callback updates only the activity. A guided success does not immediately show the available fresh reviewed variant until a conversation completion or reload triggers another load. Refresh the no-call suggestion on accepted activity feedback changes, guarded against stale responses.

## Compliance assessment

| Area | Assessment at reviewed HEAD |
| --- | --- |
| Shared attempt/receipt mechanics, legacy unknown evidence | Implemented with substantial tests; I1–I3 prevent accepting the stronger independence/progression claims. |
| No-model topic activity and structured formats | Honest teach-back fallback exists; I6–I8 leave recovery/format gaps in ordinary use. |
| Stuck help and linked Learn progression | Bounded choices and exact callback bindings exist; stale UI recovery and unrelated-task attribution need correction. |
| Notes, revision manifests and overlays | Exact revision addressing and append manifests are implemented; transitive source erasure and minor skim completeness remain. |
| Native boards and authored missions | Schema/private-view and authored progression mechanics are sound in the inspected paths; derived-board erasure needs repair. I10 also blocks small-phone drawing acceptance; remaining browser checks stay separate. |
| Memory basis, correction and personal isolation | Scope-aware identity and summary/publication fences are present; no additional blocking defect found in the inspected memory paths. This is not an exhaustive security audit. |
| Habits and care | Explicit proposal/acceptance and reminder scheduler reuse are present; check-in care statements bypass suppression. |
| Rehearsal mechanics and useful feedback | Simulation isolation, bounded turns and immediate stop are present; useful explicit debrief is missing. |
| Delivery and quality claims | Default-off flags and open live-quality/cost gate are appropriate. Broad passing suites do not establish the missing behavior or human teaching benefit. |

## Recommendations

Address the Important findings as one coordinated correction wave, retaining the frozen requirements and adding the reproduced cases as regressions. Check the same error-recovery policy across all new mutation panels instead of fixing only the two reproduced components. Recheck transitive invalidation through every public read surface and receipt, not only the new activity endpoint. After targeted checks pass, obtain an independent review of the exact correction diff and reconcile this verdict; do not replace this report with the earlier scoped approvals.

## Declined to judge

Every behavior considered but set aside is listed below for an explicit executor ruling. None is silently counted as passing.

- **Live teaching correctness, usefulness, burden, retention and next-day unaided transfer:** requires a numeric owner-approved provider cap and human observation; no live calls were authorized.
- **Live rehearsal realism, intensity calibration, emotional helpfulness and quality of any future debrief:** prompts, authored demo lines and scripted tests cannot establish these human outcomes. I9 judges the missing implementation path, not output quality.
- **Actual provider latency, billed/held cost and per-completed-session affordability:** no live baseline or authorized spending; existing reserve/reconcile integration was inspected mechanically only.
- **Final browser acceptance at 360/768/1440, focus/voice ownership, all theme/mode combinations, reduced motion and measured 12-node interaction latency:** the coordinator's browser work was still underway. Source and jsdom review do not substitute for it. The supplied small-phone screenshot was inspected for I10; this reviewer did not independently operate the browser or certify the remaining checks.
- **The fake browser server as a complete production behavior emulator:** it is a preview with recorded shapes and an explicitly limited mission path; it is not evidence for production scope, six-turn limits, safety, exposure, deletion or every branch. Those contracts were assessed in production source and targeted real-service tests.
- **Re-verifying every external factual reference linked by the authored missions:** the earlier B3 review contains its content/source checks and frozen hashes. This pass reread all authored branches and their bounded claims but did not repeat external browsing or benchmark PostgreSQL/HTTP/service behavior.
- **New arbitrary mission generation, executable simulations, freehand drawing, handwriting/vision grading and continuous capture:** outside the approved initial structured board/authored mission scope; no implementation claim inferred.
- **A separate asynchronous board-generation endpoint:** the delivery ruling explicitly uses validated scene tool arguments inside the existing budgeted conversation; that documented deviation is accepted for this review.
- **Medical diagnosis/treatment, personalized fitness prescriptions, actual counterpart response prediction or external communication:** outside general opt-in coaching and simulation; no such behavior was requested or exercised.
- **Automatic deletion of independently retained exports/backups and owner-written notes/messages quoting a source:** established retention boundaries are intentional. I4 concerns active generated teaching records and linked snapshots, not deletion of those preserved owner assets.
- **Unrelated voice work, original reference application behavior/data, deployment, publication, merging, account configuration and paid provider setup:** explicitly outside this read-only assignment.
- **The 60 repository-wide lint findings in untouched historical files:** known baseline debt; changed companion Python files were reported clean. This remains an open repository gate, not a new companion defect.
- **Final README/roadmap/checklist and browser evidence edits still being prepared by the coordinator:** not treated as runtime bugs or as completed delivery. They must describe the final corrected implementation and remaining gates accurately.
- **Exhaustive whole-repository security, scale/load and platform compatibility certification:** this is a whole-companion-change correctness/compliance review, not a security audit or broad operational certification of unchanged application code.

## Final assessment

**Ready to merge: No.** The branch provides a substantial, coherent foundation, but real user paths can still misstate independent topical evidence, retain removed teaching material, ignore care reports, and trap work behind stale or terminal states. Fix I1–I10 and reconcile the independent correction review; retain default-off capabilities and the separate live teaching-quality gate in the meantime.
