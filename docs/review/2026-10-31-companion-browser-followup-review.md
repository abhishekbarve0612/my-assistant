# Companion browser follow-up — targeted review

31 October 2026. **Accepted: no Critical, Important or Minor finding identified in this small follow-up.** The original accepted correction review remains closed.

## Scope and evidence

Reviewed `/private/tmp/companion-browser-followup-review.diff`, immutable range `f87215c5766c922ec9c41be17a8162018aa843a3` → `c52be130e28a90b1cb157edea24c336f1b7e1702`, and [the follow-up report](../release/2026-10-31-companion-browser-followup.md). Scope is the mission child-activity display guard, its response type and regression, plus the formatting-only Learn change.

Read the changed files and the directly related MissionPanel, public learning-state response and mission-history construction. CodeGraph located the learning-state boundary. Final HEAD matched `c52be130e28a90b1cb157edea24c336f1b7e1702`; no uncommitted runtime-source or test changes were present. Independently compared parsed ASTs of `src/assistant/maps/learn.py` at both commits: identical, excluding source-position attributes.

No suite was repeated. Coordinator-provided evidence: the restored-state regression failed on the duplicate form before the fix and passed afterward; full web **644 passed / 146 files**, typecheck and production build passed. Browser/scene measurements in the follow-up report are coordinator observations, not independently rerun here. This reviewer changed only this report; source, index, branch, HEAD, original voice checkout and owner data were untouched.

## Assessment of the change

- `web/src/features/learning/LearningCompanionPanel.tsx:47` establishes presentation ownership by exact current checkpoint activity ID or traversed history activity ID. At `:56–57`, both the standalone answer form and unrelated Learn completion control are suppressed for that child. The mission retains its existing answer form and continuation control in `MissionPanel.tsx:29`. Standalone activities with a different ID remain visible.
- History ownership prevents the stale parent activity projection from reappearing after advancing the mission. The guard reads the latest parent mission state, including ordinary `onMission` updates, and does not require a second answer mutation, erase a draft or alter evidence.
- `web/src/api/learningMissions.ts:6` only declares the optional `activity_run_id` already written into public history by `src/assistant/learning/missions/service.py:179` and returned at `:287`. Choice history entries without that field do not accidentally match a real activity ID. No backend schema or contract mutation is introduced.
- `web/src/features/learning/LearningCompanionPanel.test.tsx:8` uses the real panel composition and a restored response containing the same child in both projections. It checks one heading/answer form, then checks that moving the child into history removes the stale standalone projection. The test covers the reported reload/advance failure directly.
- `src/assistant/maps/learn.py:297` changes line wrapping only; independent AST comparison confirms no Python behavioral change.

## Issues and recommendation

**Critical:** none. **Important:** none. **Minor:** none identified in this diff.

Accept this follow-up as a narrow display fix. Retain the previous correction verdict and its separate live-quality/cost and delivery limitations; no additional implementation wave or expanded review is requested.

## Declined to judge

- Reopening the whole companion branch or the previously accepted I1–I10 corrections: explicitly outside this follow-up assignment.
- Independently certifying the reported browser paths, maximum-scene timing, device/theme coverage or console observations: source review cannot substitute for those coordinator-run observations.
- Live provider teaching/coaching quality, transfer, cost and latency: no external calls or numeric provider budget were authorized.
- Repeating full suites, security/load/platform certification or unrelated baseline lint debt: no runtime backend change and no expanded review requested.
- Final documentation, deployment, merge/publication, original-checkout voice changes or owner data: outside this read-only source review.

**Ready to merge within this follow-up scope: Yes.** The guard fixes duplicate and stale mission answer presentation without changing the underlying activity, evidence, draft or progression contracts.
