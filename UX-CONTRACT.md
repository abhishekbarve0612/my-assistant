# V1 interaction contract

## Approved UI/UX refinement — 28 October 2026

Source: owner-approved `docs/superpowers/specs/2026-10-28-ui-ux-refresh-design.md`, including the explicit color addition. All existing route, ownership, spending and recovery rules below still apply.

- PrimaryNav exposes the same destinations in visible Your day/Learning/Practice groups. Studio's masthead renders them inline. Active-route and inbox-count semantics remain unchanged.
- Today has one suggestion-read owner for cards and matching-workspace shortcuts. A shortcut focuses that suggestion's heading without accepting it. Failed reads show retry, with stale suggestion actions disabled. Confirmed acceptance refreshes plan/action reads without automatic scheduling; Fit into today remains explicit. The decision keeps readable confirmation and focus in its card. Open minutes forms retain their input and DOM across unrelated updates.
- Suggestion transitions and plan saves invalidate older reads. Refreshes arriving during a write are queued until it settles; pending suggestion reads keep decisions/shortcuts unavailable. A retry retains its failed/stale guard until a successful response. Reconciliation retains this visit's confirmed decision cards so delayed reads cannot restore Accept/Not now or remove the focused confirmation. A confirmed plan save remains saved if its optional task-list refresh fails; the error asks for a read, not another save.
- Bookmark failures are named per workspace. Confirmed absence is a workspace shortcut, not a saved resume point. Other confirmed resume cards stay available after a partial failure.
- Activity links require an explicitly chosen, still-available workspace. They open canonical setup routes and never start work. One shared prerequisite replaces repeated inactive-card instructions. Color has matching text/icon identity and no grading meaning.
- SourcesView alone owns source reads and writes. Its optional collection-state callback is presentation-only; parent guidance uses confirmed empty data. The promoted Add material action opens/focuses the existing mounted form and never uploads or imports automatically. Global Library retains `showSources=false`. Existing upload/paste/note drafts, exact versions and sandboxed readers remain intact.
- Conversation layout changes retain existing component identity, unsent drafts, stream subscription, Focus restoration, session tools, clocks and lifecycle locks. Shared controls keep their existing accessible names and 44px minimum targets.

Authority: `docs/superpowers/specs/2026-10-22-personal-assistant-design.md` §§6–10. Visual theme tokens live in `web/src/theme/tokens.css`; shared spacing lives in `web/src/styles.css`. DESIGN.md records preset typography and layout.

| Capability | Canonical owner | Behavior |
|---|---|---|
| Appearance | `web/src/theme/appearance.ts`, `AppearanceSettings.tsx` | Eight presets with independent Light/Dark/System, applied immediately and persisted only on this device. Native radios, visible saved/session-only status, validated startup restoration and cross-tab/device-mode updates. A theme switch retains editor DOM, focus and unsent text; it never makes a provider request. |
| Forms | `web/src/ui/Form.tsx` | Labeled native inputs, inline errors, retained input, disabled duplicate submit. Native select/date geometry is intentional for this local Mac application. |
| Status | `web/src/ui/Notice.tsx` | Inline loading/empty/error/retry; semantic live status for completed saves. |
| Dialogs | `web/src/ui/Dialog.tsx` | App-owned accessible confirmation, Escape and focus restoration. |
| Drafts | `web/src/drafts.ts` | Versioned local recovery by thread/note identity; no provider credentials. Saving a note retains its base revision so recovered stale text cannot silently replace newer work. |
| Actions | coaching API state machine | Suggested and accepted are distinct. Completion is explicit and never claims executed/verified evidence. Shrink/defer/drop call their domain transitions. |
| Personal scope | mentor APIs and scoped workspace | Personal conversation/goals/reflections stay out of learning navigation and default learning context. |
| Data controls | lifecycle/memory APIs | Export is explicit, deletion names the target/consequence and requires app confirmation. No automatic deletion. |
| Money | budget admission API | Live dispatch requires configured positive budgets. Demo results remain labeled; unknown usage is not zero. |
| Cost history | `CostHistory.tsx`, `api/costs.ts`, `api/client.ts` | Read-only 7/30/90-day reports preserve microdollar precision, unpriced counts and owner-local dates. Bounded model/daily tables, explicit CSV export, cancellation and stale-response protection; failures leave budget drafts and labeled previous results intact. |
| Integration settings | `MailSettings.tsx`, `CaptureSettings.tsx`, `ResearchSettings.tsx` | Explicit Gmail refresh preserves an edited label; dropping open imported to-dos requires confirmation. Capture keys begin masked; confirmed revocation clears the matching browser key/device ID. Research prices lock while saving. Errors and completed actions have distinct shared notice/status semantics. |
| Model choice | `features/settings/ModelSettings.tsx`, `api/models.ts` | The synced models.md contract supplies primary.chosen, the configured/serving/fallback models, stage assignments, availability reasons, tool support and prices. Explicit primary-only save/read-back confirmation; failed selections retained; uncertain saves require reload. Unavailable and unpriced paid choices cannot be newly selected. |
| Spoken voice | `SpeechSettings.tsx`, `api/voice.ts`, `useReplySpeech.ts`, `useRecordedInput.ts` | Explicit voice preference saves and local draft recovery; stale-base drafts never replace newer server preferences. Local recordings are transcribed into the current draft and never sent automatically. Read-aloud supports local audio and the documented browser fallback, one active reply, bounded chunks, Stop and cleanup. Only newly completed visible replies can auto-read after opt-in; old history never auto-plays. |
| Scrollbars/layout | `web/src/styles.css` | Visible scrollbars, bounded conversation scroll, natural page scroll for forms, mobile navigation sheet. |

| Conversation recovery | `features/conversation/useTurns.ts`, `drafts.ts` | Persist unsent text and the original unconfirmed send identity. Retry is explicit and reuses the same text/role/request ID. A different pending message is resolved before another dispatch. |
| Reading and dictation | `features/conversation/ConversationView.tsx`, `useSpeechInput.ts` | Scrolling up stops auto-follow; Jump to latest resumes it. Copy feedback and unknown/partial costs are explicit. Microphone states/errors are visible, cleanup ignores late speech, and dictation never auto-sends. |
| Owner controls | `features/settings/OwnerSettings.tsx`, `OwnerControls.tsx` | Lazy disclosures expose memory correction, export and object-confirmed deletion. Partial personal-record lookup is labeled. Cancel/Discard use non-submit buttons; successful deletion refreshes workspace navigation. |
| Route recovery | `router.ts`, `WorkspaceShell.tsx`, `LibraryView.tsx` | Route changes update title and main focus. Broken encoding and failed note/workspace lookups have recovery states without choosing a different workspace. |
| Settings recovery links | `useTurns.ts`, `router.ts`, `WorkspaceShell.tsx` | Budget errors link to Spending; model/provider/pricing errors link to Models. Fragment navigation focuses the section after loading or history changes, preserving chat drafts without automatic retry. |
| Composer input | `ConversationView.tsx` | Enter used to confirm IME composition does not send. Instructions and length errors describe the message field; oversized writing stays editable. |
| Source-folder settings | `SettingsView.tsx` | Pending mutations lock path/kind; failed input stays available for correction. Retrying a read clears the old error, and confirmed additions/removals announce completion. |
| Session controls | `FocusPanel.tsx` | Aim/park drafts recover by thread with their request IDs. Failed writes retain input, pending operations lock controls, and explicit retry never starts automatically. Read failures offer Retry without disabling chat; superseded results are ignored. |
| Workspace tab continuity | `WorkspaceView.tsx`, `ConversationView.tsx` | Tabs preserve the selected thread and reply connection. Hidden chat stops dictation and suppresses streaming scroll; returning resumes the same conversation. |
| Reply presentation | `ReplyContent.tsx`, `reply-content.css` | Assistant Markdown uses semantic elements with bounded code/table overflow. Code copying has success/failure states and waits for a settled reply. User messages and raw HTML stay literal; links reject executable schemes, and images require explicit opening. Whole-reply copy keeps source Markdown. |

Navigation may leave a recoverable local draft without interruption. An unavailable local store warns that recovery cannot be guaranteed; intentional discard is explicit. Async reads ignore superseded results and failures offer a useful retry. Changes use request IDs and revision checks. English UI and configured owner IANA time zone determine Today and reminders; Hinglish is a model delivery preference.

## DSA practice

Business source: approved DSA product plan and frontend handoff section 12 on `claude/main` (`38ab09c`, unchanged contracts at `5297921`); reviewed UI design at `docs/superpowers/specs/2026-10-24-dsa-auditor-ui-design.md`.

| Capability | Canonical owner | Behavior |
| --- | --- | --- |
| DSA setup/history | `features/dsa/DsaView.tsx`, `DsaLog.tsx` | `/dsa` opens a reference with ordered capture/paste/memory/retry recovery. Start retains its original payload/request ID until confirmed. History filters/load-more live in URL query state and apply only to the loaded 200-session window. History links resolve the owning workspace through the thread session, then replace the intermediate URL with the canonical workspace-thread URL. |
| DSA session | `features/dsa/useDsaSession.ts`, `DsaConversation.tsx` | One session read/write owner surrounds one existing ConversationView/useTurns. Server steps/clock/roles stay authoritative. Generic interview links to DSA resolve to that same thread. Skip is disabled pending a server precondition; uncoordinated tutor conversion is unavailable. |
| DSA evidence/recovery | `features/dsa/DsaEvidence.tsx`, `useDsaSession.ts` | Independent local drafts; explicit saves; no automatic append-write retry. Lost replies re-read event/state evidence; unresolved outcomes block writes until a fresh read and owner acknowledgement. Newer local edits survive an older save. Paused interviews retain editable notes/code while writes are disabled. |
| DSA spoilers/evidence labels | `ProblemDetails.tsx`, `DsaConversation.tsx`, `DsaRecap.tsx` | Active sessions omit tags, hints, similar problems, pattern suggestions and answer keys. Real interviews additionally suppress streamed assessment activities, inline flags and active-log assessments. When message ordinals are missing, live feedback stays in a labeled unanchored region rather than guessing transcript positions. Ended recaps show separate quoted Solution/Reasoning/Explanation marks with Not assessed for missing evidence. Code and case predictions are not executed evidence. |
| DSA microphone | `features/conversation/useMicrophoneOwner.ts` | Notes/chat claim a single input owner. Losing ownership cancels native/browser recording and ignores late input. Dictation changes only the intended draft. |
| DSA revisit | `features/dsa/DsaRevisit.tsx` | Optional Today card shows at most the one server-selected due item, keeps its workspace, and requires deliberate launch. A lost dismissal response is read back before any retry. Missing routes do not disable Today. |

The DSA panel uses native controls under the existing platform-popup decision. No new font, palette, scrollbar baseline, dialog implementation, chat transport or code runner is introduced.


## Daily debrief

Business source: approved Daily debrief plan, frontend handoff section 13, and verified backend `e070107`.

| Capability | Canonical owner | Behavior |
| --- | --- | --- |
| Today debrief | `features/debrief/DebriefToday.tsx`, `DebriefCard.tsx` | No card for null, bounded status reads for writing, server-owned findings and counts. Manual owner run after 17:00 in the configured timezone; no automatic generation or write replay. |
| Evidence/correction | `features/debrief/DebriefEvidence.tsx` | Exact kind/ID matching, original quotes and explicit unavailable states. Correction removes the line and excludes its evidence from future debriefs. Uncertain mutations lock writes but permit closing the sheet to reach recovery. |
| Focus tasks | `features/today/CommissionCard.tsx`, `features/debrief/DebriefCard.tsx` | Planned suggestions use shared acceptance/shrink/drop controls, with Why. New suggestions become actionable when writing completes, without reopening Today. Only card-only tasks repeat in the debrief. |
| Preferences | `features/debrief/DebriefSettings.tsx` | Explicit save, retained drafts, inline time validation, read-before-repeat recovery. Includes enabled, local write-after time, tone, one-to-three tasks and Telegram inclusion. |
| History | `features/debrief/DebriefHistory.tsx` | Latest 30 dated records under Look back. Reading and inspecting evidence never queues another debrief. |

The model may reword recorded feedback; the frontend never recomputes patterns, skill judgments, hard-day rules or task budgets. Missing source-link metadata and absent owning screens are named limitations rather than fabricated destinations.

## Scenario labs

| Capability | Canonical owner | Behavior |
| --- | --- | --- |
| Lab selection | `features/labs/LabsPanel.tsx`, `router.ts` | Workspace Practice query preserves the selected lab/run. Missing labs stay explicit; no automatic substitution or run. |
| Prediction and results | `features/labs/LabsPanel.tsx`, `LabResult.tsx`, `api/labs.ts` | Show parameter limits, assumptions and prediction units before explicit computation. Results and rule feedback come from the server. Edited input marks previous results as stale; cited results are labeled separately. |
| Lab receipt recovery | `LabsPanel.tsx`, `drafts.ts` | Preserve a pending payload/request ID across navigation. Retry is explicit and sealed. Check persisted tab state before posting; completion clears only its matching receipt. |
| Lab evidence/history | `DebriefEvidence.tsx`, `LabResult.tsx` | Exact workspace/lab/run destination. Read at most 200 lab runs, filter to this workspace, and label the window/unavailable citations. Reads never compute another result. |

## Cited note reviews

| Capability | Canonical owner | Behavior |
| --- | --- | --- |
| Evidence destination | `debrief/evidence.py`, `api/debrief.ts`, `DebriefEvidence.tsx`, `router.ts` | Additive optional note/review IDs come from the existing scoped evidence row. Link to the exact note/review/mark; older servers keep the readable unavailable-link state. |
| Saved-review selection | `features/review/ReviewPanel.tsx` | Explicit citations select the named review, never the latest as a substitute. A missing mark is reported in the correct review. Manual selection updates URL and clears the prior mark; a sole saved review remains selectable. |
| Citation recovery/focus | `ReviewPanel.tsx` | Abort or ignore obsolete reads; guard mutation callbacks after navigation. Focus the cited mark only after loading the selected review. Opening a link never requests a new review; explicit new requests navigate to their own saved review/job. |

## October 25 additions

Appearance opens through shell shortcuts in the canonical dialog and leaves the current editor mounted. Legacy Settings appearance links open that dialog. Settings groups preserve stable section anchors and independent save boundaries. Editor pairing codes remain transient; device revocation and folder sharing are deliberate. Editor feedback remains hidden during active interview turns.

Owner dates use the configured timezone; an unavailable timezone has an explicit retry state. Memory proposals require explicit approval and keep Personal separate from Learning. Cancelled corrections restore original text. Reply outcomes come from returned/persisted actions; limit labels use actual terminal reasons. Successful assistant outcomes invalidate affected records; read failures do not imply an empty collection.

Project practice remains assistant-driven, with an optional catalogue. Reads never start tasks. Starts retain request identity, ready assistant-written tasks remain selectable, and stopping a session retains its copied folder. Original-file views are read-only and do not count as completed practice. Active task links open the exact session.

Phone Settings replaces the multi-row section shortcut list with a labeled native Jump to a setting selector. It reopens and focuses a collapsed group without saving or remounting its fields. Desktop shortcuts stay available. Today readiness details are secondary, with explicit read-failure retry; commitments stay outside that disclosure.

Debrief evidence may return session_id for DSA events/interview scores. Exact-parent lookup validates the returned session identity/workspace before linking, and terminal state before opening interview feedback. A failed exact lookup remains named and retryable; it does not silently scan for a different parent. Legacy evidence lacking this metadata keeps its existing exact-match lookup. The90-day evidence window remains a server constraint.

DSA owner Skip is enabled only with the guarded_skip capability, and sends the displayed step/latest event plus a request ID. Server validation and receipt commit are atomic. Notes/code/case results use receipt IDs when supported; identical text from another write is not confirmation. A temporary practice write lock disables the existing composer and retains its DOM/draft. DSA interview actions do not transport-replay after lost responses. Switching to tutoring atomically stops the timed interview, changes DSA mode and thread role, and records transition provenance; ordinary interview switching remains unchanged.

Exact debrief evidence lookup supports old DSA events, interview scores, note marks and labs while reusing source eligibility and scope rules. Debrief history uses owner-scoped server cursors; new records do not shift older pages, failed pages retain loaded records, and legacy servers without cursors are labeled. DSA re-solve dates use the configured owner timezone for scheduling and due lookup.

## October 26 UI continuation

Regular interview timing, question identity and lifecycle actions remain server-owned. `SessionView.tsx` supplies its tools to the canonical `ConversationView.tsx` height budget. The current question remains focusable and scrollable; its controls do not force the composer offscreen. Compact-pane defaults may fold tools, but explicit expansion retains their mounted editors. Real-interview feedback remains hidden until completion. Practice feedback keeps its component identity across ending and refreshes when the live state changes. A confirmed role change updates the next-reply role without remounting the composer.

`ui/useRevealedFormFocus.ts` is the shared owner for manually revealed question/revision forms. Explicit opening and confirmed question saves reveal/focus the input; Cancel restores the opener. Recovered-open forms and history filtering do not request focus. Draft storage, mutation receipts, returned approval state and source revision semantics remain owned by existing feature/API contracts. Question-bank filters use the shared segmented button styles with `aria-pressed` state.


## Conversation setup and Focus — October 26

`NewThreadDialog.tsx` owns optional creation state, a synchronous submission guard and separate creation/aim request identities. A confirmed thread is reused when retrying a failed optional aim, including after closing/reopening the panel. Open thread navigates to that existing record without promising whether an unconfirmed aim was saved. Closing setup is disabled while its write is pending. Creating a thread never sends a chat message.

`WorkspaceShell.tsx` owns Focus visibility; `WorkspaceView.tsx` owns the independent thread-list choice. CSS visibility and stable component slots preserve transcript/composer identity and stream subscriptions. Exit Focus restores sidebar and material choices. Leaving the conversation route restores navigation. `Dialog.tsx` supports an optional open prop so Thread settings can remain mounted while closed, with native modal behavior and focus restoration on each opening. Session aim/parked questions keep their existing thread scope; explanation preferences remain workspace-wide and are labelled Workspace defaults.


## Companion learning and personal practice — 31 October 2026

| Capability | Canonical owner | Behavior |
| --- | --- | --- |
| Optional learning panel | `learning/LearningCompanionPanel.tsx` | Existing conversation remains mounted; disclosure has a bounded independent scroll. Capabilities default hidden; accepted activity changes refresh the optional assistance suggestion with a stale-response guard. |
| Activity/stuck recovery | `learning/ActivityPanel.tsx`, `StuckPanel.tsx`, `drafts.ts` | Preparing response formats initialize when ready. Definite server refusals release a command while retaining writing; uncertain requests keep the same immutable payload and ID. Stale resources offer a read/reload path. Reads never dispatch another model. |
| Board/mission | `learning/TeachingBoard.tsx`, `TeachingBoardText.tsx`, `MissionPanel.tsx` | Drawing labels stay readable in a local keyboard scroll region. Earlier steps hide later SVG elements without erasing exposure. Native text/forms remain equivalent. Fictional mission consequences and shared attempt feedback cannot imply mastery. |
| Exact note version | `library/NoteLearningPanel.tsx` | Native overlays and skim sit beside the inert stored page. Missing support shows a content-free unavailable marker. A skim diagram has a native text equivalent; no checked question is explicit. |
| Habit check-in | `me/HabitExperiments.tsx` | Only accepted experiments are active. Check-ins are self-report and preserve care/stop meaning. Pause/drop, goal-scoped reminder suppression and explicit resume share backend state; viewing creates no reminders. |
| Rehearsal | `me/CommunicationRehearsal.tsx`, `me/ChatView.tsx` | All launch/saved/continuation/return links use `/chat`. Ordinary Talk composer owns input/stream/stop. Simulation excludes real personal actions. Free finish/end is independent of optional queued quote-grounded feedback; its uncertain command, budget/cancellation and listening behavior remain explicit. |
