# Memory and retrieval round (2026-10-29)

Built from the research page https://claude.ai/artifact/MLCCYyiuc476YnYBM6pGYY (R1-R23,
with the recommended option for D1-D7) after his "start working on it with your
recommendations". The code is real, but it has only been tested in demo mode with the fake
model. Live runs need his keys.

## What changed

Memory
- **Save policy (R5, D1), on Codex's C1 rules.** What he states himself about learning or work
  is saved at once and can be undone for a week, with basis `owner_statement`, but only when
  the record names his own message and shares its key words: the model saying "stated" is
  not enough (C1: a model's say-so certifies nothing). Otherwise it becomes a proposal. Inferred, personal (Me), sensitive (health, family, money...)
  or about-other-people items wait for his OK. Duplicates are found per scope (owner,
  workspace or global, personal, kind, normalised words), as Codex's C1 asked.
- **Records with dates and history (R3, R4).** A memory can have the date it is about
  (`event_on`) and the date it stops mattering (`valid_until`). A fact that changed is
  superseded: the new record replaces the old, which is kept, retired, for history. Bases and
  review times are C1's (older memories stay `legacy_unknown`; an expired hypothesis stays out
  of every turn), and each memory line in a prompt states its basis and freshness. Forgetting scrubs stored request results, vectors
  and any summary that cited it.
- **End-of-session pass (R2, D2).** When a session closes, one light-model call per workspace
  decides what to add, update or retire, writes the session's summary and any dated
  follow-ups. Without a model, rules keep "remember that ..." and "I prefer ...". Sessions of
  "hi" and "thanks" are skipped without a call. It replaces the bookmark's old `remember`.
- **What reaches a turn (R6).** A sketch of the 12 memories that matter most (pinned, lasting,
  used, recent, near their date) sits in the cached prefix, written with exact dates ("about
  29 Oct 2026, today: you don't know yet how it went"). Up to five more that the message is
  about are added per turn by key words and, with embeddings on, by meaning (only when clearly
  ahead of the next match). Each reply records which memories it was shown and used (`GET
  /messages/{id}/memory`); one he brings up himself in a later session counts as a return,
  and two returns make it lasting (R12).
- **Chat tools (R5).** `propose_memory` now takes `basis` (stated or inferred, checked as
  above), dates and `about_others`; new
  `update_memory`, `forget_memory`, `recall_memories` and `recent_sessions`.
- **Follow-ups (R9, D3).** A dated thing he mentioned is asked about once, on or after its
  day, by the mentor in Me (and in learning workspaces for their own), and listed in the
  Telegram morning plan. Unanswered ones lapse after a week.
- **Weekly tidy-up (R10-R12, D4).** On Sunday: stale guesses (hypotheses or legacy, unused for 60 days,
  never returned to) are suggested for clearing; with a model, duplicates become merge
  proposals and up to three patterns of the week become insight proposals, each resting on two
  pieces of evidence. Nothing changes without his OK. Week chapters are written from session
  summaries, and month chapters on the first run of a month.
- **Corrections flow through (R23).** Editing or forgetting a memory removes every session
  summary and chapter that cited it.

Finding things again
- **The real question (R14).** Search by meaning now embeds his whole question, and a short
  follow-up ("and in Kafka?") is searched together with the one before it.
- **Past sessions and dates (R7).** "Last Tuesday", "yesterday", "pichle hafte", "on 3 Nov"
  become a date range. Conversation search returns matching session summaries first, then
  messages, and also searches each exchange (his message with the reply) by meaning.
- **Where he stands (R8).** A study or tutor turn about a map topic gets that topic's learner
  summary.
- **Loose matches (R19).** Hits found only by the loosest word match are marked; when all are,
  the assistant is told to say the material doesn't cover it. Misses and loose finds are kept
  for a "missing topics" view (`GET /workspaces/{ws}/missing-topics`).
- **Context budget (R22).** The per-turn context is split into named blocks with a budget;
  over it, the least needed go first (retrieved material, then attempts...). "hi" or "thanks"
  gets a slim context. Each turn's block sizes are recorded (`context_sizes`).
- **One search (R21).** `GET /workspaces/{ws}/search/all` returns material, memories,
  sessions and messages for one question.
- **Pieces (R15).** Long sections also get one vector per piece of about 500 characters; a
  piece match finds its whole section.
- **Context sentences and summaries (R16, R20, D7).** With a live light model, each new
  document gets one context sentence per section and a summary per section and for the whole
  document, through the batch API. Both are searchable; nothing happens in demo mode.
- **Better local models, only if they help (R17, R18, D6).** `qwen3-embedding:0.6b` is
  supported with its query instruction, and an optional local reranker (any `/rerank`
  server, `ASSISTANT_RERANKER_URL`, 0.3 s per call). Both stay off until the harder test set
  says they win on his Mac.

Checks (full suite: 1,124 tests pass)
- **Harder retrieval set (R13).** `python -m evals.retrieval --hard`: 122 questions (paraphrase,
  Hinglish, two words or a typo, follow-ups, and 26 the library doesn't cover) among about
  2,000 distractor sections. `--compare` runs it once per setting side by side.
- **Memory scenarios (R1).** `python -m evals.memory`: seven multi-day stories on a fake
  clock. All seven pass.

## Numbers (this container, word search only: Ollama isn't reachable here)

| Set | Right section first | In top 5 | MRR |
| --- | --- | --- | --- |
| First set (30 questions, no distractors) | 97% | 100% | 0.98 |
| Harder set, answerable (96) | 72% | 78% | 0.75 |
| · paraphrase / Hinglish / short / follow-up | 63% / 77% / 73% / 80% | | |
| Harder set, not covered (26) | said "not covered" for 100% | | |

The first set no longer tells changes apart; the harder one does. Meaning search, qwen3 and
the reranker need his Mac: run the `--compare` command in docs/operations/setup.md.

## Database

Rebased on 2026-11-02 onto main 09e960f, which has Codex's companion work (C1 is migration
1270; voice took 1300). Migrations 1310 and 1320. 1310 adds the memory record and proposal
fields C1 doesn't have (dates, retiring, pins, use counts; proposals' op, dates and source;
C1's update_record_id names an update's or retire's memory) and the tables memory_settings,
memory_passes, message_memories, follow_ups and episodes. 1320 widens chunk_embeddings' kinds and adds chunk_contexts (+fts),
section_summaries (+fts), context_sizes, and kind/best_score on retrieval_misses. Export and
deletion know the new tables.

## Still needs him

- Run the app once with his keys so a real session gets a model-made memory pass (cents).
- On the Mac: `ollama pull qwen3-embedding:0.6b`, optionally a reranker, then the
  `--compare` run; keep what wins.
- Codex: the UI in handoff section 17 (Memory page, "From memory" under replies, follow-ups
  on Today, history timeline, one search box, missing topics).
