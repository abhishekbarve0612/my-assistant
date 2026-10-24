# DSA practice UI — Codex handoff

Date: 24 October 2026. Owner approved the independently reviewed UI design. Frontend implementation is in the working tree. Independent whole-feature review and its concurrency fixes are complete; browser/device verification remains outstanding.

## User-visible work

- `/dsa`: reference opening, ordered fetch recovery, paste and confirmed-memory entry, desktop capture return, saved-problem selection, tutor/interview/pen-paper setup, Java default and retained start identity.
- Practice stays at `/workspaces/{workspace}/threads/{thread}`. The context panel adds problem/constraints, server steps, notes/dictation, code and self-reported verdicts, suggested cases and recorded reports. It reuses the existing chat stream, draft, stop/reconnect and voice behavior.
- Live flags anchor to persisted message ordinals when the server supplies them. The actual message route currently omits them, so otherwise a labeled Live feedback region preserves recorded order without guessing message positions. Real-interview assessment is withheld from activity labels, flags and active history. Patterns, hints and answer keys remain absent during solving.
- Linked interview pause/expiry keeps drafts. Explicit DSA Finish practice ends the records and prepares recap; a read never queues generation. Recap displays separate quoted marks, recorded/model provenance, unassessed states, rubric scores, timeline, revealed answer key and existing recall proposals.
- History has bounded load-more and restorable URL filters. Since the real log has no workspace ID, `/dsa/threads/{thread}` is an intermediate resolver to the canonical workspace-thread URL. Today re-solves preserve the server-selected workspace and reconcile uncertain dismissals.
- All surfaces inherit the existing eight themes and light/dark/system tokens. Setup and practice controls load separately; the latest build's main chunk is approximately 490 kB (141 kB gzip), without a large-chunk warning.

## Source and connection boundary

Backend contract: DSA addition `38ab09c` on local `claude/main`; revision `5297921` changes only LeetCode response parsing/tests, and `e070107` adds Daily debrief without changing the DSA contracts. No backend branch was merged, backend file edited, migration run against owner data, or live model/LeetCode request made.

`web/src/api/__fixtures__/dsa-contract.json` records actual FastAPI responses from an isolated archive of `5297921`, using a temporary database, demo mode and `httpx.MockTransport`. It verifies string operation counts, summary/full-problem differences, real-interview flag filtering and the workspace-free log. The isolated backend DSA suite passed **32 tests**. The first attempted test command inherited the checkout's phone-host `.env` and failed at temporary app setup; rerunning from the isolated archive removed that configuration contamination. No owner database was used.

During verification, the checked-out HEAD advanced externally to `5297921`; the matching DSA backend source is now present locally. Codex did not perform that merge or update. The running server connection/restart remains unverified. Missing DSA routes show a setup explanation while ordinary chat and Today remain usable. The auditor source subsequently arrived externally at `e070107`, under the approved name Daily debrief. Its UI and remaining opening prerequisites are recorded in `2026-10-24-codex-debrief-ui.md`. Codex performed no backend merge.

## Backend prerequisites retained from review

1. **Skip:** disabled until the route validates an expected step/revision. A stale phone must not skip the laptop's newly advanced step.
2. **Switch to tutoring:** unavailable until the interview and DSA mode transition together. The existing generic switch changes only the interview/thread.
3. **Receipts:** notes, code, case reports and step writes append without request receipts; End accepts an ID but does not replay it. The UI never automatically retries these routes. It persists the pending intent, reads the record after an ambiguous outcome and blocks further writes until reconciliation or explicit acknowledgement after a fresh read. Backend receipts/revisions remain the stronger cross-device solution.
4. **Expiry:** the linked interview can end while DSA remains active. The UI requires explicit Finish practice, preserving history/drafts and avoiding background generation from a GET.
5. **Message positions:** the real messages route omits `ordinal`, including from the SQL projection. The UI has a tested unanchored live-feedback fallback. Add `ordinal` to persisted message and turn-user-message serialization for exact inline positioning; do not derive it from an array index.
6. **Real interview activity:** backend `raise_flag` and `record_check` tool summaries can reveal assessment while the session JSON hides it. The active real-interview view suppresses those activity labels as well as flags and log assessments. Backend suppression would also protect other clients.

## Verification and environment

The initial frontend baseline was **357/357** with Node 26's experimental web storage disabled for the test process (`NODE_OPTIONS=--no-experimental-webstorage`). Without that flag, Node's global storage shadows the jsdom storage expected by existing tests; no product workaround was added.

The current combined DSA/debrief checkpoint passed **416/416 across 89 files**, TypeScript/production build, and the strict UI audit with **zero findings**. Independent review prompted tested fixes for stale context and reciprocal chat/session dispatch locks; see `docs/review/2026-10-24-ui-completion-review.md`. Target-link and accepted-smaller regressions are included in those totals; see the debrief handoff for the combined patch.

Native worktree service returned an MCP error; supplied permissions make `.git` read-only. Work proceeded in place with a baseline hash manifest, preserving prior frontend changes. No commit, push or index operation occurred. The 12ui hosted draft failed before generation (`fetch failed`); the approved existing design was reused and no generated reference is claimed.

Browser inventory is available, but starting the isolated local preview at `127.0.0.1:5182` failed with `listen EPERM`. No previous 5178 preview was listening. Actual screenshots, viewport/virtual-keyboard checks and device microphone/audio checks remain **unverified**. Component tests, the static audit and a production build do not establish rendered visual correctness.

The official DESIGN.md linter could not run because the npm registry hostname was unreachable (`ENOTFOUND`). No dependency was installed or changed. Existing design tokens were not modified.


Packaging note: checked-out HEAD subsequently advanced externally to `f8bc576` (IDE link). DSA/debrief API service files and web sources were unchanged by that commit. The cumulative patch targets that newer base; contract fixtures/backend test evidence retains its original revision attribution.
