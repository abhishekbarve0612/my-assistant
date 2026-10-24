# DSA partner and auditor: frontend preparation

Date: 24 October 2026. Status: **Independently reviewed DSA UI design, approved by the owner. Daily debrief source subsequently arrived at `e070107`; see its frontend plan and implementation handoff.**

The owner asked Codex to prepare the UI and user experience alongside Claude's backend work. This document makes the frontend scope and integration decisions reviewable. It does not report an implemented or connected UI.

## Sources and current state

- The checked-out `main` is `df7184c`. Existing frontend changes include appearance presets and recovery work; preserve them.
- The local tracking ref `claude/main` is `38ab09c`, one commit ahead. It contains the DSA backend, the approved product plan at `docs/superpowers/plans/2026-10-24-dsa-practice-partner.html`, release evidence at `docs/release/dsa-evidence.md`, and section 12 of `docs/build/2026-10-23-agent-quality-frontend-handoff.md`.
- Those three DSA documents and `src/assistant/dsa/` are **on that ref, absent from the checked-out tree**. Read them with `git show claude/main:<path>`; their absence on disk does not mean the handoff is missing. No branch switch, merge, backend edit, or data migration was performed for this review.
- The DSA release evidence records product-plan approval, including pen-and-paper rounds. Its automated results are Claude's recorded evidence, not checks rerun by Codex. Live LeetCode and model behavior remain unverified there.
- At the initial preparation checkpoint, no auditor plan or handoff was found in the checked-out documentation or the available DSA branch. The owner confirmed that the files belong to this project. The auditor's subject and workflow remain unknown; do not equate it with code security, learning assessment, or agent trace inspection.
- `README.md`, the original review brief, `DESIGN.md`, `UX-CONTRACT.md`, the router, conversation, interview and practice interfaces were inspected. The original V1 review brief is historical context, not evidence of approval for this new UI proposal.
- CodeGraph provided current-tree structural context. It does not index the unmerged DSA revision, so its source was read directly from Git. No index was rebuilt.

## Intent and boundaries

The DSA UI is a companion while the owner solves on another device. On a phone, it should answer four questions quickly: which problem, which step, what to do next, and what was recorded. It should retain the existing conversation, voice, draft and spending behavior.

The backend owns problem fetching, constraints and complexity calculations, progression, hints, timing, judgement, recap generation and revisit scheduling. The client displays returned state and sends deliberate owner actions. It must not invent a solution, compute marks, infer a successful save from a timeout, or pretend to run code.

Excluded: a code runner, full IDE, LeetCode account/submission sync, a separate chat transport, a new theme, and an auditor UI based on guessed requirements. No live paid evaluation is part of frontend preparation.

## Approaches

| Approach | Benefit | Cost |
| --- | --- | --- |
| **Recommended: DSA launch/log page plus a panel in the existing workspace thread** | Gives practice a clear entry point while preserving the canonical conversation URL, stream, recovery and voice controls. Chat-started sessions open the same interface. | Requires a small extension to conversation rendering and session discovery. |
| Independent DSA application area with its own conversation | Easier to arrange without touching the existing view. | Duplicates chat, drafts, timers and recovery; the same thread could have inconsistent behavior. |
| Add everything to the general Practice tab | Adds no top-level destination. | Mixes recall and general attempts with a focused solving session and makes the side-device flow harder to reach. |

The owner approved the first approach and implementation on 24 October 2026. The existing approved DSA plan governs feature behavior; this document defines how it fits the client.

## Proposed screens and navigation

| Surface | Content and primary action | Navigation |
| --- | --- | --- |
| DSA home | Problem number, name or link; Open problem; recent sessions; problem log | Proposed `/dsa`; Learning navigation and workspace Practice link here. |
| Problem opened | Title, source label, statement, examples, constraints; mode setup; Start practice | Remains in setup until a session is confirmed. Workspace is explicit; a workspace link preselects its workspace. Never select personal Me space. |
| Active session | Compact identity/mode header, problem disclosure, tutor step or interview controls, chat, Notes and Code disclosures | Existing `/workspaces/{workspace_id}/threads/{thread_id}` is canonical. |
| Ended session | Readable conversation, recap, three quoted marks, optional answer key, recall proposals and similar problems | Same thread URL; writes are closed and a new attempt starts a new session. |
| Problem log | Recent attempts with difficulty, mode, state and recorded verdict; completed-session topic filters | Each row opens its thread. Show the loaded history window explicitly. |
| Today revisit | At most the one due problem returned by the server; Practise again and Dismiss | Preselect its problem and workspace in DSA setup. Starting remains deliberate. |

Entering a DSA thread from chat, Today, the log, a workspace, refresh or browser history must resolve the same session. An ordinary thread's `not_found` from the DSA lookup means no DSA panel; a network/server error is not evidence of an ordinary thread. It gets a panel-level retry without disabling ordinary conversation unnecessarily.

Do not mount a second `ConversationView` or `useTurns` for the DSA panel. If the existing Interview page opens a linked DSA interview, resolve to the canonical practice thread rather than showing a second competing session controller. Keep ordinary interviews unchanged.

## Starting and fetch recovery

1. Open the reference before presenting the full setup. HTTP 200 with `found: false` is a domain failure card, not a loaded problem.
2. Render the backend's failure message and ordered `ways`. Capture opens the safe returned LeetCode URL and explains the existing Chrome extension; a phone does not claim to perform desktop capture. Returning offers an explicit saved-problem refresh. Paste opens a labeled statement form. Memory requires confirmation of the returned title. Retry is deliberate.
3. Label origins plainly: LeetCode, Captured from Chrome, Pasted, or From memory. Memory-origin constraints may be incomplete; never represent them as verified website content.
4. Offer Tutor or Interview. Interview exposes Live flags / Real interview and an optional timebox. Tutor exposes Ask first / Explain directly. Both support language and pen-and-paper; Java is the initial language. Preserve in-progress setup when switching mode, without submitting hidden options as unexpected choices.
5. Match server limits: reference 300 characters, pasted text 60,000, notes 4,000, code 12,000, failing input and actual output 500, optional timebox 5–180 minutes. Do not silently truncate input.
6. Retain the original start payload and request ID until its outcome is resolved. The Start action locks against duplicate clicks and navigates only after a confirmed session response.

Missing constraints or a pending/unavailable brief do not block starting. Show any relevant preparation status quietly; do not offer a button that opens the private answer key while active. Retrying brief generation is separate from retrying problem fetch and can involve background model work; its copy must say so and respect existing budget errors.

## Active solving experience

### Problem and spoilers

The phone shows the title and origin above a collapsed problem disclosure. Statement, examples and constraints are readable text with local overflow for long code. On desktop a bounded adjacent panel may remain open while conversation retains its scroll ownership.

Display complexity guidance from the returned `budget` object, labeled as an estimate based on the constraints. Null size/fits means unavailable, not an invitation to guess. Show `assumed` when copied superscripts were reconstructed. Do not turn estimated operation counts into a runtime guarantee.

While active, omit tags, LeetCode hints, similar-problem recommendations, `budget.usually` pattern suggestions, and the answer key from the rendered UI. This includes log filters, captions, tooltips and accessible text. Keep the allowed complexity target. A collapsed spoiler is still a spoiler if it is mounted or easily exposed; reveal these sections after ending.

### Tutor progress

Use the returned eleven `steps`, including the server's pen-and-paper titles. The compact phone header shows the current step and number. A disclosure holds the complete ordered list with text for Current, Done, Skipped and Open; do not communicate states by color alone.

The intended product flow lets the owner go back to an earlier step or skip the current step. The server marks completion through conversation; the UI does not offer a false "Mark correct" action. Lock movement while its mutation is pending, refresh state on success and explain a refusal without moving the local step. A skipped step remains recorded without punishment copy or a mastery percentage.

**Connection prerequisite for Skip:** the inspected route skips whichever step is current on the server and accepts no expected step/revision. A refresh before dispatch cannot prevent another device advancing it between the read and write. Keep Skip disabled with a plain availability explanation until the backend validates an expected step/revision and rejects a stale request. The UI must not promise cross-device step safety through post-write reconciliation alone. Back sends an explicit target, but still refreshes after a refusal or uncertain result.

### Notes, code and cases

- Notes use an explicit Save notes action and the existing speech-input behavior. Recording appends to the notes draft, never directly saves it or submits chat. Only one microphone capture may be active across notes and chat. Cancel/stop it on navigation, hide and unmount; retain keyboard input if recording is unavailable.
- Notes and code drafts are keyed by owner context/session and field. Use the shared draft system. Confirmed saves clear only the saved draft; later edits survive an older response. A storage failure gets the existing recoverability warning.
- The code disclosure is a paste surface, not an execution environment. It accepts code, a reported verdict, or both. Label the picker **LeetCode verdict you reported** and saved code **Submitted · not run here**. Pen-and-paper replaces coding copy and hides the verdict picker; manual traces remain supported.
- Suggested cases show copyable input, predicted code output, expected correct output and the assistant's reason. Label predictions as unverified. Record It failed / It passed / Didn't try plus optional actual output. In pen-and-paper mode the instruction is to trace by hand. Preserve a reported disagreement rather than presenting the prediction as proven.

### Interview and flags

Reuse the existing server-clock countdown, Pause/Resume, hint controls and feedback. DSA End uses the DSA end route so both records and the recap are updated; do not expose the generic Next question/Finish action as a competing completion path.

The linked interview and DSA session have separate lifecycles. Use this explicit combination rule:

| DSA state | Linked interview state | UI behavior |
| --- | --- | --- |
| Active | Running | Chat and deliberate evidence writes are available, subject to pending/uncertain locks. |
| Active | Paused | Retain editable local drafts, disable chat and session evidence writes, show Resume. Re-read both states after resuming. |
| Active | Ended (including timeout) | Preserve history and all drafts; disable chat and evidence writes; show **Finish practice**. That explicit action calls DSA End and prepares the recap. A GET or timer expiry never launches recap/model work by itself. |
| Active | Switched to tutoring | Explain that the interview has stopped but the DSA session has not converted; preserve drafts and offer Finish practice. Do not impersonate an eleven-step tutor. |
| Ended | Any | Read-only practice and recap. Ignore stale running controls from the linked record. |
| Active | Missing or unreadable | Retain history/drafts, show Retry session; do not invent a running clock or allow interview writes until reconciled. |

Finishing after timeout may reveal the answer key and queue generation, just like an owner-ended session; name that consequence. These are proposed client controls over existing endpoints, not claims that the backend enforces paused evidence-write restrictions.

Live flags appear after the message identified by `after_ordinal`; positive `good_move` uses a quiet textual indicator. Preserve message ordinals in the client model: they cannot be inferred from array position, a turn sequence number or current time. During streaming, a flag whose anchor is not loaded waits for reconciliation rather than attaching to a guessed message.

Real interview suppresses live assessment in the transcript, panel, active log row and announcements. The session response already filters its hidden flags, but `/dsa/log` calculates assessment fields for active sessions; do not render those values early. At end, show the actual returned timeline. The UI is spoiler control, not a claim that hidden data is inaccessible to the account owner.

The approved plan mentions switching an interview to tutoring. The current generic switch changes the interview thread role, while the inspected DSA session retains `mode: interview` and has no DSA conversion route. Do not silently offer an eleven-step tutor flow on that assumption. Treat coordinated mode conversion as a backend integration question before enabling this control.

### Refresh and cross-device continuity

Re-read the session after local writes, after a turn settles, on visibility return, and when the owner chooses Refresh. While a visible turn is running, use one bounded/coalesced session-read loop so flags can arrive during that turn; stop it when hidden/unmounted. It must not resend chat, restart jobs or restart the timer. Ignore stale responses and cancel obsolete requests.

Server records follow the owner between devices. Unsent local drafts remain device-local; do not promise cross-device draft sync. Preserve chat/editor mounts when opening a disclosure, changing appearance or reading the problem.

## Ending, recap and history

End practice names the problem and explains that practice stops and feedback is prepared. Use the existing confirmation dialog. A recap still pending does not prevent reading the ended conversation.

Display Solution, Reasoning and Explanation separately, each with its returned judgement, note and quote. Stack these at phone widths. `not_reached` means not assessed; do not turn it into wrong or zero. Event-derived marks have a visible Recorded checks label. Model recap and interview rubric scores remain distinct sources; never synthesize an overall mastery/readiness score.

For `pending`, show Preparing recap and Refresh. For `no_model` or `rejected`, preserve recorded facts and offer the route-supported retry, explaining that generation may use the configured model and budget. Stop automatic polling after a bounded window and leave manual refresh. Do not retry paid work on a timer. Reveal the answer key only when returned after `state: ended`.

The log requests at most 200 rows and initially displays a smaller batch with Load more. Filters apply to that loaded window and say so; the endpoint has a limit, not a historical cursor. Expose no topics from active attempts. A failed refresh retains labeled last-loaded results. Habits quote the server's counts and denominator; no psychological interpretation or streaks.

Revisits use the supplied workspace/date and at-most-one due result. Do not reproduce the 3/10/30-day scheduler or select a replacement problem on the client. A read failure must leave the rest of Today usable. Dismissal reads server state before another attempt if its result is uncertain.

## Reuse and proposed implementation boundaries

All paths below are **future frontend files**, not existing implementation.

| Responsibility | Proposed owner | Existing behavior to reuse |
| --- | --- | --- |
| DSA contracts/transport | `web/src/api/dsa.ts` | Shared API request/error handling; exact route schemas from `38ab09c`. |
| Start, recovery and log | `web/src/features/dsa/DsaView.tsx` | Field/Button/Notice, router, shared drafts. |
| Session discovery/read/write | `web/src/features/dsa/useDsaSession.ts` | Stale-read cancellation, retained drafts and explicit reconciliation. |
| Practice context and controls | `web/src/features/dsa/DsaPanel.tsx` | Existing conversation mount and interview control primitives. |
| Recap | `web/src/features/dsa/DsaRecap.tsx` | Existing rubric/quote and recall-proposal patterns. |
| Revisit | `web/src/features/dsa/DsaRevisit.tsx` | Optional isolated Today read, existing date formatting. |
| Fake responses | `web/src/api/fakeDsa.ts` | Existing fake API boundary; deterministic fixtures, no LeetCode/model calls. |

Small shared edits will be needed in route/navigation, Today, `ThreadRole`, role labels/validation, message ordinals and conversation extension points. Add both `study` and `dsa_tutor` where the real server roles require them; the current frontend is behind the earlier Study handoff too. Session-specific roles must not become arbitrary generic thread-creation options. Lock the DSA role selector to the server-managed session role.

Keep any new styling scoped under the existing theme variables and spacing scale. Preserve all eight presets and light/dark/system modes. No feature-specific hard-coded palette, font download, new navigation shell or replacement chat implementation.

## Integration gaps to carry to Claude's workstream

| Evidence | Consequence | Proposed handling |
| --- | --- | --- |
| DSA source is on `claude/main`, not checked out | The running checked-out backend cannot serve these routes merely because the handoff exists. | Build fake-backed frontend separately; connect and contract-check after an intentional backend integration preserving local edits. |
| Notes, code, cases, step and recap-retry bodies have no request ID; most append events | Blind retries can duplicate evidence or advance another step. | Never automatically retry. Snapshot event IDs before a write; on ambiguity re-read and compare new events and payload. If it remains ambiguous, retain the draft and require explicit reconciliation. Request receipt/revision support for robust multi-device writes. |
| End accepts `request_id` but its inspected implementation checks active state before any receipt replay | Replaying End after a lost success may return `session_ended`. | Re-read first; an ended session is success for the UI. Ask backend to clarify/strengthen receipt behavior. |
| Generic tutoring switch does not update the DSA mode | UI could show interview flags while claiming tutor progression. | Keep the action unavailable until a coordinated transition is specified and tested. |
| Skip accepts no expected step/revision | Another device can advance the session between refresh and dispatch, causing Skip to target a step the owner did not see. | Require a server precondition before enabling Skip; client locks and post-write reads cannot solve this race. |
| Interview expiry/pause does not transition the DSA session | DSA can remain active while chat is refused and no recap has been queued. | Apply the lifecycle table above; preserve drafts and require explicit Finish practice after expiry. |
| Existing `ChatItem` drops message ordinal; `useTurns` validates a fixed role allowlist | Inline flags cannot anchor reliably; DSA pending sends cannot recover correctly. | Preserve ordinal from persisted messages and extend all role consumers deliberately; add focused recovery tests. |
| The only DSA update stream is ordinary turn activity, not a typed DSA event stream | Step/flag state may change before reply completion. | Coalesce visible-session reads with turn activity; backend can later add typed invalidation events without duplicating the chat stream. |
| Auditor handoff absent | Its primary task, data, controls and placement cannot be determined. | Obtain its exact path or synced revision; review that source before designing its screens or routes. |

These are integration findings, not requests to change backend code in this frontend preparation task. No external message was sent.

## Acceptance checks for the implementation

1. Fixture-backed transport covers `found: false`, each fallback, all session modes/states, null budget, pending/no-model/rejected recap, and exact mutation limits. A capture return refreshes saved problems without pretending the phone captured the page.
2. Start retains payload/request identity on uncertainty; duplicate clicks create no extra client dispatch. Notes/code/case/step ambiguous writes require read reconciliation and retain drafts. Skip stays unavailable until a server precondition exists; then test a step advance occurring between the client's read and dispatch and require a stale-write rejection.
3. Active tutor, live interview and real interview show the correct controls. No tag/hint/answer-key/pattern leaks through log filters or accessible names. Pen-and-paper hides verdicts and uses returned step names.
4. Flags anchor by persisted ordinal across reload/reconnect. Chat transport, drafts, IME Enter, stop/reconnect and voice continue to work. Notes/chat microphone ownership is exclusive.
5. End reconciles an already-ended session; late recap updates cannot reopen the composer or erase newer writing. Exercise every lifecycle-table combination, including timeout during a reply and pause on another device. No read starts a recap; explicit Finish practice does. Quotes and evidence labels retain their source and missing-assessment state.
6. Today still works if the DSA route fails. Revisit dismissal and session launch preserve workspace ownership. Deep links and ordinary interviews resolve correctly.
7. Run frontend typecheck, focused behavior tests, full frontend suite and production build. After backend integration, compare fixtures with real isolated FastAPI responses. Run no live model or LeetCode request as an incidental test.
8. In a real browser check 320/375/414/768/1280/1440px, keyboard, open disclosures/selects, long statements/code, virtual-keyboard reachability, focus restoration, dark mode and representative structural presets. Inspect all presets for layout overflow. Static tests alone do not establish visual correctness.

## Auditor intake, without invented scope

When the auditor source arrives, establish: what it audits, who initiates it, which inputs it reads, whether a run can incur model cost, the returned states/results, whether findings are advisory or actionable, and whether any proposed action requires owner confirmation. Then map its entry/list/detail/recovery surfaces against the existing shell.

Reuse canonical primitives and theme behavior only where the actual contract agrees. Do not reuse DSA marks, hint ladders, readiness, practice timers, or code-security terminology just because the second feature is called an auditor.

## Delivery status

Prepared: source inspection, DSA screen/behavior design, existing-client impact, integration gaps, auditor intake boundary, implementation acceptance checks and independent builder review. The review identified the Skip race and linked-interview lifecycle gap; both are addressed above and recorded in `docs/review/2026-10-24-dsa-ui-builder-check.md`. The owner approved the layout and implementation. See `docs/superpowers/plans/2026-10-24-dsa-frontend.md` and `docs/build/2026-10-24-codex-dsa-ui.md` for implementation and verification status. The auditor source subsequently arrived under the approved name Daily debrief; see `docs/superpowers/plans/2026-10-24-debrief-frontend.md` and `docs/build/2026-10-24-codex-debrief-ui.md`. Existing backend/frontend work remains intact.
