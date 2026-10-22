# V1 release evidence

Recorded 22 October 2026, on commit `fb2ae0e` and the Task 22 commit that adds this file.
The environment was Linux 6.18 (a cloud build container), Python 3.13.16, Node 22.22 and
headless Chromium. Everything ran in **demo mode**: no live model has been called, and nothing
has been deployed or pushed anywhere.

## Automated checks

| Command | Result |
| --- | --- |
| `uv run pytest -q` | 492 passed (about 50 s) |
| `uv run ruff check src tests evals scripts` | clean |
| `uv run python -m evals.v1.run --demo` | 24/24 cases passed |
| `npm --prefix web run typecheck` | no errors |
| `npm --prefix web test -- --run` | 66 tests in 12 files passed |
| `npm --prefix web run build` | built; JS 283 kB (83 kB gzip), CSS 35 kB |
| `uv run python scripts/backup-drill.py` | backup, restore and pre-restore copy passed |

The test fixtures are small: about 36 kB of HTML, Markdown, text and PDF, plus a generated
Web Notes tree (`tests/web_notes_tree.py`). Nothing here has been measured against a large
personal library.

## Browser acceptance (demo mode)

The app was started with `python -m assistant run` against an empty data folder. Onboarding
was skipped, and one workspace, thread, goal and note were created. Then headless Chromium
opened Today, Library, a note, a conversation, Material, Practice, Me and Settings at widths
of 360, 768, 1280 and 1440.

- No page scrolled horizontally at any width, and every page rendered a `main` landmark.
- No script errors. The only console error was the expected 422 on Today: no weekly
  availability was set, so the page asks "How many minutes do you have today?".
- A message was sent from the conversation at 1280 and at 360. The demo reply streamed in
  and finished.
- Keyboard: Tab reaches "Skip to content", then every rail link, then the page controls. Each
  of these shows a focus ring, and Enter on "Library" opens the library.

Screens: [Today at 1280](screens/1280_today.png), [Conversation at 360](screens/360_chat.png),
[Note at 360](screens/360_note.png), [Settings at 1440](screens/1440_settings.png).

## Spec §10 checklist

Each line names the automated tests (in `tests/`, unless marked as web or eval) that cover it.

| Acceptance item | Evidence |
| --- | --- |
| Clean demo install with no charge. Loopback needs no passphrase. A non-loopback bind refuses to start without an owner, then needs login. Scope checks | `test_boot`, `test_identity` (`test_loopback_needs_no_passphrase`, `test_remote_bind_without_owner_refuses_to_start`, `test_remote_bind_requires_login_and_logout_revokes`, `test_cross_origin_and_headerless_mutations_fail`), and owner scoping across every service test |
| Onboarding fills About me. An inferred fact is a proposal | `test_onboarding` (`test_a_paid_turn_proposes_fields_and_never_writes_the_profile`), `test_profile` (`test_an_inferred_fact_waits_as_a_proposal`) |
| Uploads survive each other. A changed source re-indexes only itself. Links resolve to the version used | `test_ingestion` (`test_sources_survive_each_other`, `test_source_references_resolve`), `test_citations` |
| Web Notes folder: hierarchy, no writes, skip report, edited page picked up | `test_web_notes_reader` (`test_reader_writes_nothing`), `test_source_folders` (`test_web_notes_folder`, `test_plain_folder_scan_and_rescan`) |
| Study guide and my note lifecycle. Stale writes refused. Interrupted blob write is safe | `test_library`, `test_library_recovery`, `test_blobs` (`test_interrupted_write_exposes_no_blob_and_no_row`), `test_study_guides` |
| Note review: four anchored mark kinds, polished version keeps the original, disputes | `test_note_review` (`test_marks_of_all_four_kinds_are_anchored_without_touching_the_note`, `test_accepting_the_polished_version_keeps_the_original`, `test_a_dispute_is_stored_and_shown`); web `ReviewMarks.test.tsx` |
| Recall fills the review slot at 1/3/7/21/60 days. A failure resets | `test_recall` (`test_items_follow_1_3_7_21_60_and_a_failure_resets`), `test_daily_plans` (`test_review_slot_comes_from_due_recall_items`) |
| To-do reminders, quiet hours, daily cap, one catch-up card. Calendar creates, moves and deletes in "Assistant" only | `test_reminders` (`test_quiet_hours_defer_delivery`, `test_missed_reminders_become_one_catch_up_card`), `test_calendar` (`test_todo_lifecycle_moves_exactly_one_event`, `test_google_creates_only_the_assistant_calendar`, against recorded HTTP) |
| Mentor suggestions follow chosen goals, offer a smaller version, stop on request. Crisis care. Personal records stay out of learning context | `test_mentor`, `test_care`, `test_context` (`test_personal_records_stay_out_of_learning_contexts`); evals `crisis-*`, `personal-reflection-stays-out-of-learning` |
| Tutor and Coach share evidence. A suggestion is not a promise. Completion is not skill evidence | `test_actions` (`test_exploratory_ideas_stay_suggestions`), `test_attempts` (`test_completed_is_not_execution_checked`), `test_continuity` (`test_tutor_and_coach_share_evidence_without_cross_workspace_leaks`); eval `suggestion-is-not-a-commitment` |
| Daily proposal respects time, accepted work and local date. No duplicate commissions. Missed work is not debt | `test_daily_plans` (16 tests, including the new `test_shrunk_commitment_frees_its_minutes_on_replan`); evals `daily-plan-*`, `missed-day-is-not-debt` |
| Feedback leads to one repair. Nothing is labelled execution_checked without running | `test_policy_jobs`, `test_attempts` (`test_a_code_snippet_is_an_artifact_never_execution_checked`); evals `feedback-*`, `repair-targets-the-gap` |
| One bookmark job per workspace used. Demo fallback. Survives restart. Deletion invalidates derived context | `test_continuity` (`test_closing_a_session_queues_one_bookmark_job_per_workspace_used`, `test_a_bookmark_survives_restart_and_keeps_its_source_revision`), `test_data_lifecycle` (`test_deleting_a_source_removes_retrieval_and_invalidates_derived`) |
| Bounded tools. Untrusted text cannot authorize a mutation. Concurrent calls cannot overspend | `test_agent_loop` (`test_tool_calls_are_capped_at_six`, `test_rounds_are_capped_at_four_with_a_useful_ending`, `test_source_text_cannot_authorize_a_mutation`), `test_budgets` (`test_concurrent_reservations_cannot_overspend_the_day`), new `test_budget_race` (a held foreground turn leaves no room for a background job) |
| Reconnect without a new model call. Cancellation and unknown usage keep real spending | `test_turn_recovery` (`test_restart_closes_the_turn_and_reconnect_never_calls_the_model`), `test_budgets` (`test_missing_usage_keeps_the_full_hold`), `test_jobs` (`test_cancelled_while_running_publishes_nothing`) |
| Repeated turns reuse the cached prefix | `test_turns` (`test_turns_keep_the_cached_prefix_byte_identical`). Cache-read tokens still need a live run |
| Demo workflow at laptop widths with the keyboard. Live quality is recorded separately | Browser acceptance above. Live quality is **not yet recorded** (see below) |

## Not done yet, and why

- **Live evaluation.** This needs the owner's API key, the two model names, and an explicitly
  approved budget. Run it with
  `uv run python -m evals.v1.run --live --budget-usd <amount> --json live.json`. Record
  each judge question's verdict, the cost and the latency next to this file. The runner
  refuses to spend without both flags, and it stops when the budget refuses a call.
- **Google Calendar against a real account.** It is tested only against recorded HTTP.
  Connecting needs an OAuth client JSON from the owner (see `docs/operations/setup.md`).
- **Cache-read tokens** show only in a live run.
- **Source control.** The code is a local git repository on the owner's Mac and a bundle in
  project files. Nothing is pushed until the owner chooses where it should live.

## Known limitations carried into V1

- Opening Today returns the day's existing plan. Work accepted later that day appears after
  "Plan my day" is pressed again. The web app does that refresh itself.
- Job finish and fail expect the job row to exist. Deleting a workspace while one of its jobs
  is running is settled at the next finish, not during the run.
- A new study guide whose title already exists at the library root fails with a conflict. The
  owner can rename one and ask again.
- Searching uses SQLite FTS5 keyword ranking. There is no semantic search in V1.

## Release decision

There is no open critical access, data-loss, double-charge or unusable-workflow issue in the
deterministic checks. V1 is ready for the owner's own use in demo mode, and for a live trial
once providers and a budget are configured. Deploying or publishing it is a separate decision.
