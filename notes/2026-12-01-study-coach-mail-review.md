# Study Coach mail review — 2026-12-01

Scope: the daily email loop from commit `5d47e95` — scheduling, Gmail send, reply intake,
engagement caps. Matrix: `notes/matrices/study-coach-mail.md`.
Evidence: 148 backend tests pass (mock), ruff clean, `interpret_reply` run on sample replies.
No live Gmail or model calls.

## Findings

| # | Sev | Row | Finding | Fix | Decision |
|---|---|---|---|---|---|
| 1 | important | R4 | Email reply "I want to study …" silently rewrites the track title/goal, stales every step and unlinks subscriptions. Chat turns the same sentence into a draft. | Ignore goal/title changes from email; leave the text in the discussion so chat drafts it. | open |
| 2 | important | R3, R5 | Most natural replies record nothing: only exact phrases count. The step isn't marked done and nothing lightens. | A: widen the regexes · B: constrained model classification (spec §7) behind the regex fast path *(recommended)* | open |
| 3 | important | M2 | Non-DSA morning note sends the generic template while the model step is still generating; DSA waits up to 4 min. | Apply the same wait to non-DSA tracks. | open |
| 4 | unverified | R1 | Reply matching requires Gmail to keep our synthetic `Message-ID`. If Gmail rewrites it, no reply is ever read and the general scanner's exclusion fails too. | Check one sent note's "Show original". If rewritten: match `In-Reply-To` to the anchor's real `Message-ID` (anchor identity is already proven by `provider_ref`). | open |
| 5 | minor | M3 | A generated non-DSA step repeats every day until reported "completed". | Design call — rotate after N offers, or regenerate after a partial. | open |
| 6 | minor | D4 | A failed reset/weekly letter still counts toward the cap; owner can be paused without ever receiving it. | Count only `sent`/`unknown` contacts. | open |
| 7 | minor | D5 | Telegram rejection becomes `unknown` (not retryable). | Map Telegram 4xx to `failed`. | open |
| 8 | nit | M6 | Morning catch-up can land a minute before the evening check-in. | Skip morning within ~1 h of evening time. | open |
| 9 | nit | — | Reply poll gated on `now.minute % 5 == 0`; a drifting tick skips a poll. | Track last-poll time instead. | open |
| 10 | nit | — | Replies rejected before `reply_ids` is updated are re-fetched raw every 5 min. | Bounded; leave. | open |
| 11 | process | — | Plan Task 1 boxes are unticked; the 27 Nov reviews' storage boundary (#1) and canonical-planner integration remain open by recorded compromise. | Tick/annotate the plan so the docs match reality. | open |

## What's solid

Unknown sends are never retried; dispatch uses a lease and revision check; the recipient is
re-verified against Google userinfo on every send; replies are bounded in size, part count and
quoting; forwards are dropped; receipts make reply handling idempotent.

## Summary

| Section | Kind | Gist | Still open |
|---|---|---|---|
| Findings | review | 3 important, 1 unverified load-bearing, 3 minor, 3 nits, 1 process | all 11 |
