# DSA Frontend Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. The owner approved the reviewed UI design and implementation on 24 October 2026.

**Goal:** Provide the DSA launch/log page, practice-thread companion, recap and Today revisit using Claude's existing contracts.

**Architecture:** Add isolated DSA API and feature modules. Preserve the canonical workspace conversation and extend it with session context, fixed roles, ordinal-anchored flags and refresh notifications. Keep the unmerged backend untouched; deterministic fake routes permit development before integration.

**Tech Stack:** React 18, TypeScript, existing Vite/Vitest, shared native fields/buttons/dialogs, existing theme tokens.

**Spec:** `docs/superpowers/specs/2026-10-24-dsa-auditor-ui-design.md` (independently reviewed; owner approved).

## Global constraints

- No backend merge/edit, migrations, personal-data writes, live model or LeetCode calls.
- Preserve existing working-tree changes. Native worktree service is unavailable; `.git` is read-only under the supplied filesystem policy. Execute in place with a baseline file manifest and no commit/push.
- The 12ui draft service failed before generating any candidates (`fetch failed`); reuse the approved project design, existing components and theme tokens. No generated design is claimed.
- Keep Skip disabled pending a server expected-step/revision precondition. Do not offer the uncoordinated tutoring switch.
- Notes 4,000; code 12,000; case actual/failing input 500; paste 60,000; reference 300 characters. No silent truncation.
- No automatic mutation retry for event-appending endpoints. Preserve drafts and reconcile uncertain writes.
- Auditor implementation waited for its source; `e070107` subsequently supplied the approved Daily debrief. Follow-up: `2026-10-24-debrief-frontend.md`.

## Review focus

- A mutation commits but its response disappears: read-before-retry and preserve newer local edits (tasks 1, 3, 4).
- Real-interview assessment leaks from history or accessible labels before ending: suppress it throughout active surfaces (tasks 2, 4).
- An interview pauses/expires on another device while DSA stays active: retain drafts and require explicit finish (task 4).
- A late response or recording targets a different thread/editor: cancel obsolete work and keep one microphone owner (tasks 3, 4).
- The backend route is missing or optional DSA data fails: ordinary chat and Today remain usable (tasks 4, 5).

## Task 1: Contracts, transport and deterministic API

**Files:** Create `web/src/api/dsa.ts`, `dsaTypes.ts`, `fakeDsa.ts`, `dsa.test.ts`; extend `api/fake.ts`, `contracts.ts`.

**Interfaces:** Typed problem/session/log/revisit structures matching `38ab09c`; `openDsaProblem`, `getDsaSession`, `getDsaThreadSession`, `startDsaSession`, `writeDsaSession`, list/retry helpers. Fake routes share threads/messages with FakeServer.

- [x] Write transport tests for found-false, non-retried writes and start identity; observe RED.
- [x] Implement wrappers and deterministic fake routes; observe GREEN.
- [x] Add `study`/`dsa_tutor` roles and optional persisted message ordinals without arbitrary session-role creation.

## Task 2: Launch, fetch recovery and history

**Files:** Create `features/dsa/DsaView.tsx`, `ProblemDetails.tsx`, `DsaLog.tsx`, `dsa.css`, `__tests__/DsaView.test.tsx`; extend `router.ts`, `WorkspaceShell.tsx`, `PracticeView.tsx`.

**Interfaces:** DsaView receives ShellData; setup links encode problem/workspace in URL; successful start uses `paths.thread`.

- [x] Test phone-first setup, paste/memory fallback, retained start payload and hidden active topics; observe RED.
- [x] Implement exact server-shaped setup and ordered fallbacks, log filters scoped to 200 loaded records; observe GREEN.
- [x] Lazy-load the DSA destination and preserve canonical theme/navigation behavior.

## Task 3: Session controller and conversation extensions

**Files:** Create `features/dsa/useDsaSession.ts`; extend `ConversationView.tsx`, `useTurns.ts`; test in `__tests__/DsaSession.test.tsx` and conversation tests.

**Interfaces:** Single controller exposes session/loading/error/locked state, read refresh and deliberate mutation; conversation exposes scoped context and per-message ordinal slots plus settled/activity refresh notifications. Existing useTurns remains the only chat transport.

- [x] Test stale read suppression, no automatic append-write retries, uncertain reconciliation and DSA send-role recovery; observe RED.
- [x] Implement fixed session roles, ordinal preservation and coalesced visible-session refresh; observe GREEN.

## Task 4: Practice panel, evidence forms and recap

**Files:** Create `DsaPanel.tsx`, `DsaEvidence.tsx`, `DsaRecap.tsx`, `DsaConversation.tsx`, associated tests; extend workspace and interview entry routing.

**Interfaces:** DsaConversation wraps one ConversationView; panel receives the shared session controller. Server lifecycle controls chat/evidence availability; explicit DSA End handles expiry. Notes/code drafts use shared recovery.

- [x] Test tutor/pen-paper/live/real modes; paused/ended/missing linked interviews; hidden solutions; unassessed marks; pending recap; observe RED.
- [x] Implement collapsible problem/steps/evidence, server clock controls, confirmed End, factual case reports and three quoted marks; observe GREEN.
- [x] Reuse speech hooks with exclusive microphone ownership. Preserve drafts on failed/late saves and navigation.

## Task 5: Today revisit and optional-route recovery

**Files:** Create `DsaRevisit.tsx` and tests; extend `TodayView.tsx`.

**Interfaces:** Optional read-only card consumes the one due revisit and links to setup with supplied workspace/problem; dismissal reconciles after uncertainty.

- [x] Test missing-route isolation, correct workspace launch and uncertain dismissal; observe RED.
- [x] Implement isolated optional card; observe GREEN.

## Task 6: Verification, independent review and handoff

**Files:** Update `DESIGN.md`, `UX-CONTRACT.md`, `docs/build/workstreams.md`; create `docs/build/2026-10-24-codex-dsa-ui.md`.

- [x] Run focused and full frontend tests, typecheck, production build and strict UI audit; record actual outcomes.
- [x] Use browser tools if available; otherwise record the specific limitation and leave visual QA unclaimed.
- [x] Obtain one independent whole-change review, address material findings with regression tests, and rerun checks.
- [x] Record changed files, backend connection prerequisites, auditor source status and remaining verification limits. Do not commit or push.
