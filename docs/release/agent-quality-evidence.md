# Agent quality: evidence

Date: 2026-10-23
Review: https://claude.ai/artifact/JHsabnNbrfgrRfawyUkFYy (22 findings, 5 phases, decisions D1 to D6)
Approved: Abhishek, 2026-10-23 12:36Z ("start fixing things, without waiting for my input"), so
every recommended decision applies.
Branch: `agent-quality`, built on main effc1e7.

## How it was measured

A feel set of 22 everyday conversations (`evals/feel/cases`), run with
`uv run python -m evals.v1.run --demo --feel`. Demo mode checks what the model is given and
what it can do: prompts, context, tools, output room and saved records. Questions about how a
reply reads are marked "judged live only" and need a live run (D5: about $2 a run, with his keys).

| | Cases passing | Notes |
| --- | --- | --- |
| Before (main effc1e7) | 5 of 21 | docs/release/feel-baseline.json |
| After (this branch) | 22 of 22 | docs/release/agent-quality-feel.json; one case added in phase 4 |

The full test suite passes: 775 tests (`uv run pytest -q`), ruff clean.

## What changed, by finding

| Finding | Change | Where |
| --- | --- | --- |
| Memory was never written | The assistant proposes memories from chat and at session end; he confirms; a chat "yes" accepts (D1, D2) | continuity/memory.py, agent/everyday.py, continuity/service.py |
| The bookmark writer never saw the conversation | It reads the session's last 30 messages; the fallback picks up his last question | continuity/service.py, prompts/bookmark.md |
| Roles were blind to today | Every turn but the interviewer gets today's plan, open work, things waiting for his OK, due recall and reminders; in Me also practices and how he feels | agent/everyday.py, agent/context.py |
| Prompts never mentioned tools or the app | One companion voice, and a "What you can do here" section per role | prompts/companion.md, prompts/*.md |
| Missing everyday tools | today, set_reminder (D4), quiz_me, recall_result, search_conversations, save_decision, save_reflection, propose_memory, accept_suggestion, propose_about_me | agent/everyday.py |
| Too many roles to choose from | A default Study role, tutor and coach in one (D3) | workspaces, policies, prompts/study.md |
| Noisy note prefetch | Topic words only; "explain that again" borrows the earlier question; 3 passages | agent/context.py |
| 1,200-token cap, truncation treated as done | Room by detail setting (1.5k, 3k, 6k); a cut-off reply is continued once, then marked `length` | conversations/service.py, agent/loop.py |
| Tight loop limits and canned limit lines | 8 rounds, 10 tool calls, 120 s; a limit is a `limited_by` chip, with the sentence kept only when nothing was said | agent/loop.py |
| No transient retry | One silent retry before any output | agent/loop.py |
| Care check misfired on "kill them" | Harm-to-others language in a technical sentence is not a crisis; self-harm patterns unchanged | mentor/service.py |
| Template-only evening summary and weekly check-in | A note in the assistant's own words when a live model is set; the record stays the summary | agent/jobs.py, prompts/day_note.md, week_note.md |
| Unused initiative setting, unused name | Both reach the conversation prompt | prompts/__init__.py, workspaces/service.py |
| History dropped tool work | Each reply keeps a note of what its tools changed; messages list it as `actions` | conversations/service.py |
| Onboarding and reflection were separate systems | Me gets to know him in conversation (About me proposals) and keeps reflections from chat | agent/everyday.py, prompts/mentor.md |
| All-or-nothing structured output | Failing list items are dropped; anything else gets one repair round | agent/structured.py |
| Auto search preferred paid search | Free engines first (D6) | research/web.py |
| Private Chatty helpers imported | Chatty exports public names for them | chatty/providers, agent/providers |
| No small-model profile | Ollama models get core tools, three rounds and a note | agent/loop.py, contracts.py |

## Still needs Abhishek

- A live feel run (D5, about $2) to judge how replies read, not just what they are given.
- The UI for memory chips, the name field, limit chips and notes: handed to Codex in
  docs/build/2026-10-23-agent-quality-frontend-handoff.md.

## Not done, on purpose

- A second, model-based care check for ambiguous messages. The deterministic fix covers the
  known misfire; a paid call before every flagged message is worth deciding after a live run.
