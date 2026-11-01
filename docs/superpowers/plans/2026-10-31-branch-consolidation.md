# Consolidate outstanding work into main

**Authorization:** the owner explicitly requested all necessary stranded branch work be reviewed, repaired where needed, and brought into local main. A remote push was not requested. This is integration of existing features, not a new product design.

**Baseline:** main/origin/main `3600cb1`. A fresh remote fetch found no additional remote work. Source worktrees were clean after the owner's commits, and no stashes exist. The editable integration checkout is `/private/tmp/my-assistant-consolidation`, branch `codex/consolidate-main`.

## Inventory

| Reference | Disposition |
| --- | --- |
| codex/companion-evolution `59f7252` | Nine commits missing from main: reviewed implementation and delivery. Latest snapshot includes `.venv` and `web/node_modules` links to this machine; exclude those environment artifacts from the consolidated product. |
| codex/ui-ux-refresh `2c1cd09` | Seven unique feature commits from older base `7fd9f15`, actually changing 23 files. Use a three-way merge; do not restore its older whole tree over newer main features. |
| gemini/voice-mode-improvements `c290924` | One saved phase-3 voice commit, 21 changed files. Review before merge; fix concrete defects and preserve original source branch. |
| claude/main, remotes/claude/main, v1-completion-backend, remotes/claude/v1-completion-backend, mac-local, model-providers | All already ancestors of main; no duplicate import needed. |

## Steps

- [x] Inventory local/remote refs, worktrees, staging and stashes; fetch without pruning.
- [x] Preserve source tips and establish writable isolated integration checkout.
- [x] Capture focused baseline; merge companion, UI and voice histories while preserving newer features.
- [x] Independently review voice/UI work and resolve all blocking findings with regression tests. Review packages/reports are under `/private/tmp/my-assistant-consolidation-audit` until copied into delivery evidence.
- [x] Remove tracked dependency links without touching their targets; reuse installed dependencies locally. Resolve migration-number collision and verify both existing branch database upgrade paths.
- [x] Run focused checks, full backend/web/typecheck/build, synthetic demo/backup and browser integration checks. No paid provider calls or owner-data migration.
- [x] Independent combined review, fix blocking findings and record exact evidence.
- [x] Recheck source tips/main for concurrent changes; fast-forward local main only to the tested consolidation. Preserve source branches and do not push.

## Review focus

- Voice interruption or rejected sends must preserve typed text and must not remain stuck thinking.
- IME composition, draft recovery, stop/start races and code-only TTS must be usable.
- UI grouping must retain newer Talk/project/map destinations and explicit query-driven selection.
- Migration1220 exists on both companion and voice branches: an upgrade cannot skip a feature table or voice setting because another branch already marked that version applied.
- Source branch histories, documentation and user-owned data must survive; environment links must not ship as product content.

## Rulings

- Ruling: the user's explicit consolidation request authorizes routine local merges, conflict resolution and necessary fixes; no repeated approval is requested. Cost if wrong: reversible local commits, with originals preserved; no external publication.
- Ruling: the native integration worktree is read-only under current filesystem policy and cannot be archived as the task's primary checkout. Leave it detached at the baseline and reuse its integration branch in a writable temporary worktree. Cost: the app attachment points at the baseline checkout; the temporary checkout and branch are authoritative until integration.
- Ruling: dependency symlinks included in a source snapshot are machine artifacts, not feature content. Remove only those tracked links from the integration, preserve installed targets, and ignore local replacements. Cost: fresh checkouts install dependencies from the existing lockfiles as usual.


## Integration record

- Baseline: 39 focused voice/map/lifecycle tests passed in 12.79s.
- Companion history fast-forwarded to59f7252; UI merged asb5ccdc8 with MapPanel/topic URLs, sole-workspace auto-selection, Talk navigation, AskBox/SessionCard, 30-minute initial plan and hidden-empty active-project behavior preserved.
- UI regression: Talk navigation failed before correction; merged navigation/Learn/Today/material/source suites passed25tests afterward.
- Gemini history merged after review; voice repair is delegated to the reviewer as implementer, with a separate combined reviewer still required.
- Migration repair: voice step1300 is unique; known Gemini1220voice-only metadata is reclassified transactionally before companion1220runs. Six disposable tests cover fresh, main, companion, Gemini and unknown-shape rollback; existing settings/owner rows survive and restart is idempotent.
- Orphan audit: the only unreachable commit18cdd4a is an earlier documentation snapshot. Compared with source tip59f7252, only the two dependency symlinks differ; no unique product work is stranded there.
- Ruling: preserve newer main's sole-workspace auto-selection rather than the older UI branch's explicit-only selection. Explicit workspace/topic URLs still control deep links and changing workspace clears the old topic. Cost if wrong: restoring the older selection preference would be a small UI change; no saved work is changed.

- Final independent review accepted production HEAD `ee6e7bf139df151fd6086673d220eadeeb8c72ad` after microphone-retry and nested/mixed-code speech regressions were repaired. The historical findings and follow-up verdict are preserved in the combined review report.

- Final broad checks: backend 1,314 passed / 2 skipped; web 696 passed across 149 files; typecheck/build passed. Independent review also accepted the test-only synchronization correction at `4d9e31c`.

- Local main fast-forwarded from `3600cb1` to reviewed consolidation plus evidence `22eb838`. Source tips were unchanged; all inventoried source histories are ancestors of main. Primary checkout is clean on main; remote main remains `3600cb1`. Post-merge migration/voice backend smoke passed 37 tests in 2.30s. Source branches and worktrees are retained.

- Post-merge frontend check on main: LiveVoice passed 23 tests in 7.90s. An initial command used the wrong test path and selected no files; the corrected path produced this result.
