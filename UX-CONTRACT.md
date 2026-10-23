# V1 interaction contract

Authority: `docs/superpowers/specs/2026-10-22-personal-assistant-design.md` §§6–10. Visual tokens live in `web/src/styles.css`; DESIGN.md records the visual identity.

| Capability | Canonical owner | Behavior |
|---|---|---|
| Forms | `web/src/ui/Form.tsx` | Labeled native inputs, inline errors, retained input, disabled duplicate submit. Native select/date geometry is intentional for this local Mac application. |
| Status | `web/src/ui/Notice.tsx` | Inline loading/empty/error/retry; semantic live status for completed saves. |
| Dialogs | `web/src/ui/Dialog.tsx` | App-owned accessible confirmation, Escape and focus restoration. |
| Drafts | `web/src/drafts.ts` | Versioned local recovery by thread/note identity; no provider credentials. Saving a note retains its base revision so recovered stale text cannot silently replace newer work. |
| Actions | coaching API state machine | Suggested and accepted are distinct. Completion is explicit and never claims executed/verified evidence. Shrink/defer/drop call their domain transitions. |
| Personal scope | mentor APIs and scoped workspace | Personal conversation/goals/reflections stay out of learning navigation and default learning context. |
| Data controls | lifecycle/memory APIs | Export is explicit, deletion names the target/consequence and requires app confirmation. No automatic deletion. |
| Money | budget admission API | Live dispatch requires configured positive budgets. Demo results remain labeled; unknown usage is not zero. |
| Model choice | `features/settings/ModelSettings.tsx`, `api/models.ts` | Primary-model override only, per the backend handoff `docs/build/2026-10-23-backend-reply-to-codex.md`. Explicit save and read-back confirmation; failed selections retained; uncertain saves require reload. Native select, shared draft recovery and inline status. Live API response compatibility awaits the detailed backend contract. |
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
