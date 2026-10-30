# Personal companion UI review — 30 October 2026

Verdict: **changes required**. Four Important findings; no Critical findings identified.

Scope: C4 source review against the approved memory/personal-coaching plan, Task 4, and design §§8–9. Reviewed the named Me, Talk, memory, API and conversation integration files and their relevant backend response/state contracts. No production or test files were changed, no full suites or paid calls were run, and no owner data was accessed. CodeGraph tools were unavailable in this reviewer session; targeted reads of the named files were used. Fake support and browser evidence were still being completed by the implementing agent and are not treated as findings.

## 1. Important: a successful habit check-in crashes the Me view

Locations: `web/src/api/personalCoaching.ts:14`; `web/src/features/me/HabitExperiments.tsx:66–67`, `:22`, `:79`. Backend contract: `src/assistant/mentor/coaching_routes.py:66–74`, `HabitService.check_in` in `src/assistant/mentor/habits.py`.

`checkHabit` declares the POST response as a complete `Habit`. The actual route returns the new check-in record: its own ID, experiment ID, outcome, note and other report metadata, without `checkins`, title or habit state. `HabitCard` passes that response to the habit replacement function, which appends it because its ID is a check-in ID. The resulting card reads `habit.checkins.length` and throws. Every successful real-backend report therefore saves the report but breaks the view immediately afterward.

Correction: model the actual check-in response and merge it into the correct habit, or fetch the authoritative habit after the successful POST. A failed follow-up read must retain the accepted report/request identity and avoid reposting it with a fresh ID.

Validation: exercise each report outcome using the real response shape; confirm the card remains usable, the correct history grows once, and retry/reload does not create a second report.

## 2. Important: pause/end/finish use a stale revision throughout a running reply

Locations: `web/src/features/me/CommunicationRehearsal.tsx:44–50`, `:56`. Backend revision change: `src/assistant/mentor/rehearsals.py:184–191`.

Starting a turn increments the rehearsal revision before the stream begins. The parent UI reloads only when `onTurnState` reports false, so it retains the pre-send revision for the entire running reply. Clicking Pause rehearsal, End rehearsal now, or Finish and look back during that interval sends the old revision and receives `stale_revision`; the running provider turn continues. Retrying the saved choice also retains that old revision. This breaks the explicit pause/stop-during-turn behavior at the point where it matters most.

Correction: reconcile the accepted rehearsal revision when turn creation succeeds, while keeping stop available during sending and streaming; handle the acceptance/stop race without silently retrying unrelated stale edits. Refreshing only after completion is insufficient.

Validation: hold a real-contract counterpart stream open, click each control, and assert the server state changes and the running turn stops without waiting for normal completion. Include clicking while turn creation is still pending and after reload into a running turn.

## 3. Important: a stale recovered habit edit becomes permanently uneditable

Locations: `web/src/features/me/HabitExperiments.tsx:32–38`, `:44–52`.

A reproducible single-tab flow is: open Change experiment, type a draft, cancel, pause or resume the experiment, then reopen Change experiment. The persisted draft restores the previous `base_revision` even though the component was mounted with the new revision. Saving is rejected by the backend's base-revision check. The catch path keeps `pending` for every failure, which disables every field and Cancel change; the only remaining action retries the same rejected payload forever. Reload also recovers this lock. A change in another tab produces the same result. Definitive validation failures have the same recovery problem.

Correction: distinguish a definitive rejection from an uncertain network result. Preserve the owner's text, allow an explicit review/rebase against the latest accepted experiment after a conflict, and give rejected drafts an editable/discardable path. Keep the original payload and request ID only while its acceptance remains uncertain.

Validation: recover an edit after the base revision changes; force a revision rejection; verify the owner can review the latest base, preserve their edits, and submit or cancel through the UI without deleting browser storage. Also verify ambiguous failures still retry the original request unchanged.

## 4. Important: failed reconciliation discards uncertain mutation IDs

Locations: `web/src/features/me/HabitExperiments.tsx:20`, `:80`; `web/src/features/me/CommunicationRehearsal.tsx:42`, `:55`.

Both reload functions catch read errors and resolve normally. Their error actions nevertheless clear the saved pending command in `.then(...)`, so even a failed reload discards the only idempotency key. For example, a habit check-in is accepted but its response is lost; Reload experiments also fails while offline; the pending report is cleared and the next click sends a new ID, creating a duplicate report once connectivity returns. The same pattern can create a second continuation segment after a lost continuation response. Successful reads also need to establish the original operation's outcome before enabling a replacement mutation.

Correction: make reconciliation return an explicit success/result, preserve pending commands when the read fails, and resolve uncertain operations by replaying their original immutable payload and ID or by checking an authoritative receipt/result. Do not equate an attempted read with a confirmed outcome.

Validation: simulate accepted POST + lost response + failed GET, reload the component, then retry. Assert the original payload/ID survives and exactly one check-in or continuation exists.

## Scope observations

The changes reuse the established conversation composer and per-thread draft keys. Habit creation stays an explicit proposal, reminder opt-in is explicit, and the new entry points live in Me/Talk. Legacy memory origin is labeled unknown. No redesign/theme mutation or new automatic acceptance/reminder-on-render path was identified in the reviewed UI. These source observations do not substitute for the implementer's outstanding browser and contract checks.
