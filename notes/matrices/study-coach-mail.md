# Study Coach mail — case matrix

Surface: scheduled study notes (morning/evening/reset/weekly), on-demand "fresh note",
and Gmail reply intake. Code: `src/assistant/study_coach/{delivery,email,replies,directions,engagement,selection}.py`.

Dimensions: track kind (DSA / non-DSA) · time of tick (before morning / morning window /
evening window / quiet hours) · candidate state (none / generated / captured source) ·
reply wording (exact phrase / natural / setting-like / forwarded) · Gmail outcome (ok / 4xx / 5xx / lost) ·
engagement state (active / replan_needed / paused).

| ID | Case | Reach | Status | Evidence |
|---|---|---|---|---|
| M1 | Morning note, DSA track, model step ready within 4 min | direct | works | tests pass (mock) |
| M2 | Morning note, non-DSA track, no candidate & no source | direct | **broken** | code trace: `delivery.py:150-165` waits only when `dsa`; sends `_fallback` template while job runs |
| M3 | Same generated non-DSA step repeats daily until reported "completed" | direct | unverified (design?) | `service.py:468-476` refuses a 2nd proposed step; `selection.py:152` picks the only candidate |
| M4 | Evening check-in on a day with no practice | direct | works | `delivery.py:144` only skips empty *morning* |
| M5 | Wake after sleep: one current note per channel, no replay | reachable | works | key `date:channel:kind` + `_current_kind` |
| M6 | Morning catch-up a minute before evening time → two notes back to back | reachable | unverified | `_current_kind` has no margin |
| D1 | Gmail 5xx / lost response → `unknown`, never auto-retried | reachable | works | `email.py:97-109`, `retry_delivery` |
| D2 | Worker dies mid-send → stale `dispatching` becomes `unknown` | rare | works | `claim_delivery` lease |
| D3 | Target edited between claim and dispatch → not sent | reachable | works | revision check in `_dispatch` |
| D4 | Reset/weekly letter fails → still counts toward the 5-contact cap, never resent | rare | **broken** (minor) | `engagement.next_contact` counts failed records |
| D5 | Telegram API rejects (e.g. bot blocked) → `unknown`, not retryable | reachable | **broken** (minor) | generic `except` in `_dispatch` |
| R1 | Reply matching survives Gmail's handling of our custom `Message-ID` | direct | **unverified — load-bearing** | Gmail docs silent; reports of rewrite to `X-Google-Original-Message-ID` |
| R2 | Exact phrase reply ("Done!", "too much. less tomorrow", "stuck on X") | direct | works | ran `interpret_reply` |
| R3 | Natural reply ("Done, it was fun", "completed thanks", "Not today, busy") | direct | **broken** | ran `interpret_reply`: no state → discussion only, no check-in |
| R4 | Reply "I want to study a bit less this week" | direct | **broken — data damage** | ran it: retitles track + goal, stales steps, unlinks subscriptions; chat drafts the same change instead |
| R5 | Reply "pause for a week" | direct | **broken** | not recognised; only exact "pause" works |
| R6 | Forwarded / quoted / oversized / multipart-attachment reply | reachable | works | `_new_text` returns "" |
| R7 | Reply from another sender or account | reachable | works | `_owner_message` + `_verify_address` |
| E1 | 10 silent study evenings → one reset, ≤4 weekly, then pause | direct | works | tests pass (mock) |
| E2 | Rest days don't count as silence | direct | works | evening only sent with `available_minutes` |

## Teacher redesign rows (2026-12-01, spec `docs/superpowers/specs/2026-12-01-study-coach-teacher-design.md`)

| ID | Case | Reach | Status |
|---|---|---|---|
| T1 | Natural reply ("Done, it was fun", "completed thanks") → outcome recorded | direct | broken today → plan T3 |
| T2 | "Not today, busy with work" → same assignment re-issued next session | direct | new → T3, T4 |
| T3 | Same assignment missed 3–4 sessions → `check_in` letter, daily notes stop | direct | new → T4, T5 |
| T4 | "Stuck / didn't understand" → reframe or step back; unfinished piece set aside and returns | direct | new → T2, T4 |
| T5 | "Make it smaller" on a small task, no reason → teacher input, not applied | direct | new → T2, T3 |
| T6 | "Only 20 minutes tomorrow" → hard session cap | direct | new → T2 |
| T7 | "I want to study a bit less this week" → no goal change | direct | broken today → T2, T3 |
| T8 | Explicit "move my deadline to 2027-01-15" → applied with typed date | direct | → T2 |
| T9 | Explicit "pause" by email → paused before the next note | direct | → T2, T3 |
| T10 | Reply arrives while no model is available → note held, reply retried, 7-day expiry to discussion | reachable | new → T3, T5 |
| T11 | Teacher output late (>10 min) or revision changed → discarded; template re-issues open assignment | reachable | new → T5 |
| T12 | Teacher returns a link/resource id not supplied, or minutes over the session → rejected, retried, then template | reachable | new → T1, T4 |
| T13 | Mixed reply "Done. Move my deadline to 2027-01-15" → both applied | direct | → T3 |
| T14 | Setup chat: model offers draft when ready; "looks good, give it a go" starts coaching | direct | new → T7 |
| T15 | Setup chat with no topics → outline proposed and saved on start | direct | new → T7 |
| T16 | Track created by form with no topics → first morning letter proposes outline | direct | new → T4 |
| T17 | Requested fresh note → optional `extra`, day's assignment unchanged; no model → error | direct | → T6 |
| T18 | App: report in chat records outcome; check-in form gone | direct | new → T7, T9 |
| T19 | Telegram `/study done` and `/study stuck because …` | direct | → T8 |
| T20 | Telegram and email get the same letter for a slot | direct | new → T5 |
| T21 | Owner replies after midnight → report counts for the note's date | reachable | → T3 |
| T22 | Existing vault (version 1) opens after upgrade; history intact | direct | new → T2 |
| T23 | Two active tracks → one teacher call and one letter per slot | reachable | → T5 |

Not covered in this pass: the Study Coach web view, chat setup flow, practice lists, vault crypto.
