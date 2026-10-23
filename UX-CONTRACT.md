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
| Scrollbars/layout | `web/src/styles.css` | Visible scrollbars, bounded conversation scroll, natural page scroll for forms, mobile navigation sheet. |

Navigation may leave a recoverable local draft without interruption. An unavailable local store warns that recovery cannot be guaranteed; intentional discard is explicit. Async reads ignore superseded results and failures offer a useful retry. Changes use request IDs and revision checks. English UI and configured owner IANA time zone determine Today and reminders; Hinglish is a model delivery preference.
