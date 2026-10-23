# Frontend completion and Anthropic merge handoff

Date: 2026-10-23. Owner: Codex. This pass was completed at Abhishek's request while Anthropic was paused. It supersedes earlier frontend reports listing four failing tests or two type errors. Backend source, provider adapters, migrations, voice mechanics, .env and personal data were not changed.

Subsequent update: [Settings and chat follow-up](2026-10-23-codex-settings-followup.md). Current cumulative patches include that pass as well. Latest verification is 188 passing tests; the 177-test result below records this earlier pass.

Latest update: [Session controls and tab continuity](2026-10-23-codex-session-focus-handoff.md), with 198 tests passing. The current cumulative patch includes all three passes; earlier test totals describe their respective delivery states.

Current delivery: [Reply readability](2026-10-23-codex-reply-readability-handoff.md), with 204 tests passing. Current cumulative packages also include this feature and its pinned frontend dependency.

## Completed UI work

| Area | Result |
| --- | --- |
| Model settings | Primary-model picker, explicit save/discard/default reset, saved-state summary, readiness/pricing labels that preserve unknown values, read-back confirmation, uncertain-save recovery and local draft recovery. |
| Conversation recovery | Unsent text survives navigation. An unconfirmed send persists its original text, role and request ID before dispatch. Retry is deliberate, reuses that identity, preserves a newer draft and blocks an unrelated send until the original is resolved. Synchronous duplicate sends are refused. |
| Reading replies | Scrolling up stops automatic following. Jump to latest resumes it. Replies can be copied with success/failure feedback; reported costs distinguish exact, partial, unknown and unpriced values. Interviewer replies use the correct accessible role label. |
| Dictation | Starting/listening/stopping feedback, clear permission/device/network errors, safe start-failure handling, no duplicate microphone sessions, no trailing transcription after cancellation or navigation, and no automatic sending. Dictated/recovered text resizes the composer like typed text. This is browser dictation, not the backend spoken-voice feature. |
| Settings recovery | Spending limits load independently of usage. A usage refresh failure no longer makes a successful limit save look unsuccessful. Invalid limits focus the first affected field, values cannot change during save, and stale usage is labeled. Calendar setup has Check connection; calendar and notification loads show progress. |
| Memory and data | Previously unreachable controls are mounted through two initially collapsed, lazy-loaded Settings disclosures. Memory correction/forgetting and export/deletion controls are reachable. Deletion names its object and requires confirmation; workspace navigation refreshes afterward. Learning records stay available with an explicit partial-data notice if personal-space lookup fails. |
| Navigation | Route changes update the tab title and focus main. Malformed URL encoding opens the missing-page state. |
| Library recovery | Failed workspace loads offer Retry. Failed direct-note lookups do not open another workspace; they preserve the link and offer retry/browse recovery. |
| Shared controls | Button now defaults to type=button. Intentional submissions must use type=submit. The current JSX form audit found only three implicit Buttons, all Cancel/Discard actions; these can no longer submit accidentally. |
| Demo API parity | GET review history no longer reaches the review mutation handler. Source-location listing is implemented. Isolated model and owner-control fixtures support frontend review without personal data. |

## Verification

- Before the model-settings work: 130 tests passed, four failed, and two frontend type errors blocked the build.
- Final full frontend suite: **177 passed, zero failed, across 44 test files**. The four original failures are resolved. Twenty-five tests were added in this follow-up pass, in addition to the eighteen model-settings tests.
- `npm --prefix web run build`: passes, including the TypeScript check and Vite production build. The existing type errors were fixed with the optional `against` declarations accepted by the library contract.
- Strict frontend design audit: zero findings.
- Functional coverage includes recovery/navigation, duplicate/uncertain sends, microphone lifecycle/errors, scroll-follow, copying, cost labels, model persistence, partial data, explicit deletion and cancellation, spending/report isolation, and calendar rechecking.
- Final accessibility refinements received targeted model/conversation tests and a production build after the full-suite run.
- Real browser visual verification is **not claimed**. The local Chromium launch was denied by the sandbox's macOS Mach-port boundary. BrowserAct workflow retrieval also failed because its log directory was outside the permitted write roots. No repeated approval prompts or sandbox escalation were requested. Narrow layouts, native select popup rendering, and live microphone behavior still need device/browser review.

## Merge packages

- `.sync/codex-frontend-complete.patch`: cumulative source/design patch for both the model-settings work and this pass, based on the local pre-model state. Use this when none of the Codex frontend changes have been merged.
- `.sync/codex-ui-completion.patch`: incremental changes from the already-delivered model-settings state. Use this after the original model patch is already present.
- `.sync/codex-frontend-complete-files.json`: file hashes and the changed-file list for review.

The checkout has no .git directory. These are reviewable patches, not commits against revision 871bacf. The cumulative baseline is reconstructed from the local before-pass snapshot and the original model patch. Both packages are checked against their matching local bases; they are not claimed to apply without conflicts to the newer Anthropic source.

Preserve the V4 Gmail/Capture/Research additions in SettingsView, the API modules and styles. Do not overwrite newer shared files with complete older copies. `styles.css` and `App.tsx` were left unchanged. Merge the small changes to SettingsView, WorkspaceShell, api/fake.ts, api/contracts.ts, api/mentor.ts, router.ts and Button.tsx carefully. In any newer V4 forms, audit intentional submit Buttons for an explicit type=submit before adopting the new default.

## Backend integration notes

The endpoint paths and absolute primary PUT body are confirmed by the backend reply, but revision 871bacf and docs/operations/models.md are still absent locally. The catalog/settings response adapter remains isolated in api/models.ts. Its provisional fields and accepted envelopes are documented in the earlier model-settings implementation report. Align it with real response fixtures after the backend sync, then run the model tests. No paid provider calls or live-model success are claimed.

The current memory and lifecycle routes were inspected before exposing their existing UI. Personal-space lookup failures now leave learning-only deletion choices usable and visibly incomplete; the underlying missing personal-space backend methods are still Anthropic's work. The fake preview deliberately refuses downloadable export generation with a clear backend-required message; it does not offer a fake ZIP as a real personal-data export.

Native voice transport, audio transcription/playback, V4 Gmail/Capture/Research and the detailed cost-report screen are not implemented by this pass. Their newer backend/frontend source was not locally available, and no parallel replacement APIs or competing backend implementations were created. The existing Me view remains the canonical personal screen; the older standalone PersonalControls/ReminderPreferencesSection implementations were not duplicated in that view.

## Review the UI locally

The isolated preview is available at http://127.0.0.1:5178/settings while the dev server remains running. To restart: `VITE_FAKE_API=1 npm --prefix web run dev -- --host 127.0.0.1 --port 5178 --strictPort`. It uses illustrative records and no paid providers. Open Memory and data disclosures to review those flows. Normal app mode continues to call the real owner-scoped backend; absent model routes produce an explicit availability state while other Settings sections remain usable.
