# Companion evolution — delivery evidence

31 October 2026. Branch: **`codex/companion-evolution`**. The approved implementation is saved locally, with new learning, visual and personal capabilities default-off. The independent [whole-branch review](../review/2026-10-30-companion-whole-branch-review.md) found ten Important issues; the [single correction review](../review/2026-10-31-companion-correction-review.md) accepts all ten fixes and the three original minors at runtime commit `f87215c`. No residual blocking correction finding remains. A final formatting-only change to `maps/learn.py` has an identical parsed syntax tree and closes its 101-character lint line.

The subsequent [browser follow-up review](../review/2026-10-31-companion-browser-followup-review.md) also accepts the mission display guard at `c52be13`.

This is an implementation checkpoint suitable for deliberate opt-in evaluation, not a claim of proven learning benefit, complete browser/platform certification, deployment or default enablement.

## Delivered behavior

| Workstream | Implemented |
| --- | --- |
| Learning | Eight typed activity formats, reviewed starters, bounded stuck help, optional assistance suggestions, conservative evidence and bound lesson checkpoints. Ordinary tutor help, hints, reveals and disputed grades cannot be promoted into unsupported independent progress. Generated activities and rubric review use existing jobs/budgets and recover honestly after cancellation/failure. |
| Notes | Immutable revision manifests, anchored personal teaching overlays and no-call skim. Native companion content stays beside the unchanged inert HTML reader. Source/attempt removal invalidates generated teaching text and transitive drawings/overlays/receipts while retaining owner-authored answers. |
| Visual practice | Validated structured scenes, readable local drawing/text controls, owner labels/connections, saved steps and three authored mission families. Deterministic choices and replay make no model call; fictional outcomes do not imply measured real-world performance or mastery. |
| Personal companion | Inspectable memory basis/freshness and correction fences; opt-in habit experiments/check-ins and scoped care/reminder suppression; bounded communication rehearsal using the existing Talk composer. Simulation cannot create real personal actions or ordinary memories. Free finish/end and a separate optional budgeted, quote-grounded feedback/cancel path are present. |

The [mechanical whole-loop evidence](2026-10-30-companion-mechanical-evidence.md), [correction report](2026-10-31-companion-fix-wave.md), and [delivery decisions and costs](2026-10-30-companion-delivery-rulings.md) preserve detailed scope and trade-offs. Historical plan checkboxes that combine implementation with unperformed acceptance conditions remain unchecked rather than implying full acceptance.

## Verification observed

All data was disposable/synthetic; model outputs were authored local responses. No live provider API, personal data migration, external communication or reference-checkout change was used.

| Check | Result |
| --- | --- |
| Full backend | **1,282 passed, 2 skipped in 163.03s**. `/tmp/companion-corrections-backend-final.log`. Local HTTP fixtures required permission to listen on loopback. |
| Latest focused backend review cases | **21 passed** including two later-added HTTP cases. The independent reviewer reran these: 21 passed in 7.37s. Covers prose/dispute/topic boundaries, transitive erasure, care-note scope/retry/resume, terminal jobs, real scripted policy/accounting, explicit feedback/cancel and removed-quote publication. |
| Full web at route correction | **644 passed / 146 files in 45.53s** after the browser follow-up. `/tmp/companion-browser-final-web.log`. |
| Final two-key UI adjustment | **16 passed / 5 focused files**, and typecheck passed. `/tmp/companion-final-key-ui.log`, `/tmp/companion-delivery-typecheck.log`. Reviewer read the exact two-key diff. |
| Typecheck/build | Passed. `/tmp/companion-browser-final-build.log`. The existing >500KB chunk-size warning remains. |
| Python lint | No findings in companion-changed Python files. Repository-wide Ruff still has **60 baseline findings in 12 untouched files**; that repository gate is open. `/tmp/companion-delivery-ruff.json`. |
| Strict UI audit | Zero findings. `/tmp/companion-corrections-ui-audit.log`. This static audit is not a substitute for human accessibility review. |
| Frozen demo feel cases | **22/22 passed**. `/tmp/companion-corrections-demo.log`. Frozen companion scenarios were not rewritten; unobserved human questions remain pending. |
| Backup/restore | Disposable CLI drill passed; companion-specific export/restore and deletion journeys also pass in the backend suite. `/tmp/companion-corrections-backup.log`. Separately retained exports/backups are intentional snapshots. |

Backend commands used `PYTHONPATH=/private/tmp/my-assistant-companion-resume/src` and `UV_CACHE_DIR=/tmp/companion-uv-cache` with `uv run --no-sync`. Web commands explicitly selected Node 24.13.0. Demo evaluation ran outside the checkout to avoid dotenv. The original checkout's unrelated voice branch was preserved; the active implementation worktree is `/private/tmp/my-assistant-companion-resume`.

## Browser samples

Native in-app browser against a real loopback demo backend and Vite preview, with all three capabilities enabled only in disposable preview settings. The final browser runtime supported actual viewport overrides; those were reset after checking. The earlier temporary iframe harness was removed.

Observed at **360×900**, **768×1000**, and **1440×1000**, using **Desk/light** and **Cobalt/dark** across the sample:

- A conversation draft survived opening/collapsing practice, entering/leaving Focus and a full reload. The composer remained reachable while the practice panel scrolled independently.
- Keyboard stepping saved drawing step 2; reload restored it. Owner label submission through native keyboard controls appeared in the equivalent text description. Phone drawing labels retained readable size in their own scroll region.
- Completed the failing-service mission through a saved decision, hint, actual assessed answer, continuation and bounded fictional debrief. The original chat draft remained present. The subsequent [browser follow-up](2026-10-31-companion-browser-followup.md) completed all three authored families and checked midpoint recovery; backend tests cover the other branches.
- Created and accepted a synthetic habit. A blocked check-in saying stop/unwell changed support to “Support paused after your stop request.” No reminder was implicitly requested.
- Created a rehearsal, received an explicitly authored demo counterpart reply, finished immediately, requested optional feedback and cancelled it. The saved transcript remained available. The launcher initially exposed an obsolete `/talk` link; it was corrected to canonical `/chat` and a regression now exercises the actual router.
- A browser console read exposed duplicate sibling keys in the learning panel. Distinct component prefixes corrected them; a fresh tab returned zero console errors. Midpoint mission reload also exposed duplicate child activity presentation, corrected in the browser follow-up with a real response-shape regression. No claim is made about physical microphone permission/transcription or live provider stop timing.

Evidence images, all synthetic:

- [Phone drawing before correction](screens/companion-360-drawing.png).
- [Phone drawing after correction](screens/companion-360-drawing-after.png).
- [Tablet mission completion](screens/companion-768-mission.png).
- [Desktop mission in Cobalt dark](screens/companion-1440-dark-mission.png).
- [Phone rehearsal after feedback cancellation](screens/companion-360-rehearsal.png).
- [Maximum twelve-node scene on a phone](screens/companion-360-max-scene.png).

## Remaining gates

- **Live quality and operating cost:** no numeric provider budget was authorized. Teaching correctness/usefulness, coaching realism, burden, actual latency/charges and next-day unaided transfer need capped live runs and human observation. Scripted accounting tests do not establish affordability.
- **Exhaustive browser acceptance:** each mission at every width, reduced-motion emulation and physical voice/focus ownership remain unperformed combinations. The maximum drawing now has observed computed-style/font/overflow samples in all eight light/dark presets at 360px; that is not every-control theme certification. Maximum-size literal/long-label scene behavior and local stepping measurements are now recorded in the browser follow-up; those six samples are not percentile/performance certification. The observed samples above must not be read as all-device certification.
- **Repository-wide lint:** 60 pre-existing findings remain in unchanged files. New companion source is lint clean.
- **Small polish:** a few regression titles retain their historical failure wording; assertions are correct. This reviewer-noted minor is deferred.
- **Owner acceptance and integration:** default enablement, merge/push/PR, publication and deployment were not performed. Setup documents the independent flags without editing the owner's `.env` or model/budget settings.

## Trying the saved implementation

See [setup](../operations/setup.md#optional-companion-learning-and-coaching). Enable only the desired `ASSISTANT_COMPANION_LEARNING_ENABLED`, `ASSISTANT_COMPANION_VISUAL_ENABLED` and `ASSISTANT_COMPANION_PERSONAL_ENABLED` flags in a deliberate local configuration; visual requires learning. These settings do not authorize provider spend. A synthetic preview is useful for evaluating interaction, while ordinary setup and lockfiles remain authoritative for a fresh checkout.
