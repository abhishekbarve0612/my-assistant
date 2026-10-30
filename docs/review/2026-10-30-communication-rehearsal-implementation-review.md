# C3 communication rehearsal implementation review

Date: 30 October 2026. Independent, scoped backend review of the working tree at HEAD `49548eefce3c18483f06d2399644509f39a9196f`, comparing C3 changes against `3600cb1` where useful. Requirements: companion evolution design §8.3 and memory/personal coaching plan Task 3. This review does not cover the entire companion diff, C4 UI, or release acceptance.

## Verdict

**Ready for the C3 backend checkpoint. No Critical or Important defect found in the reviewed paths.** The implementation meets the bounded simulation, isolation, transcript linkage, stop, recovery, and explicit unavailable-feedback contracts. This is a mechanics verdict, not a claim of demonstrated coaching benefit or approval to enable the whole personal companion release.

The unavailable debrief is an allowed implementation choice: finishing makes no second provider call, returns an actual owner quotation with its message ID, and leaves observation, alternative, and experiment empty. The unused debrief prompt does not establish that model-generated feedback has been implemented or evaluated.

## Compliance and implementation evidence

| Contract | Reviewed evidence |
| --- | --- |
| Dedicated personal simulation and owner scope | `mentor/rehearsals.py:27` checks owner and active personal workspace; `:89` creates a separate mentor thread with `simulation=1`. `workspaces/service.py:190` excludes simulations when selecting the ordinary personal thread. |
| Generic chat cannot bypass role/state/cap | `mentor/rehearsals.py:139` supplies preflight; `:145` checks binding, active state, cap, role, and supplied revision. `conversations/service.py:160` invokes this inside the mutation before inserting the turn. Its existing running-turn check serializes accepted turns. |
| Six completed counterpart turns, explicit continuation | `mentor/rehearsals.py:157` links accepted/completed/stopped/failed turns; `:196` updates each accepted link once; `:204` increments completed turns and moves the sixth to debriefing. `:95` permits a linked continuation only after the parent segment ends or reaches debriefing. |
| Idempotency after finish | `conversations/service.py:214` skips preflight for receipt replay, while `apply_once` retains payload matching and bypasses new turn creation. The in-transaction guard still applies to new requests. |
| Stop, budget refusal, and restart | `mentor/rehearsals.py:230` stops running turns before finishing/pausing/ending; `:239` notifies the existing stream cancellation signal. Literal stop/care submissions end the segment at acceptance (`:184`) and take the stop/care path (`conversations/service.py:385`). Recovery closes interrupted turns through the same completion hook; no provider redispatch is introduced. |
| No real tools during simulation | `conversations/service.py:639` removes advertised native and server tools. `agent/tools.py:265` rejects all tool dispatch for a simulation thread before grouped or direct handlers execute; `:952` checks the persisted thread flag. |
| Simulation stays out of ordinary context | `agent/context.py:105` packs only rehearsal instructions/scenario for the bound thread. `agent/everyday.py:706` excludes simulation threads from ordinary conversation search, including its shared semantic candidate filter. `continuity/service.py:104` and `:408` exclude simulated dialogue from bookmark inputs and deterministic fallback. `conversations/summaries.py:42`, `:115`, and `:158` exclude simulations at read, generation, and publication. |
| Owner memory cannot certify fictional transcript evidence | `continuity/memory.py:708` rejects simulation source threads; `:734` applies the same check to supporting thread/message references. Direct owner-origin remember calls pass these checks at `:185`, as do proposal paths. A separate owner-authored statement outside the simulation remains possible. |
| Privacy lifecycle | `mentor/rehearsal_schema.py` declares owner/workspace/thread/turn/message dependencies; `lifecycle/tables.py:21` classifies both tables for export. `lifecycle/deletion.py:194` scrubs receipts mentioning erased child IDs; `:222` traverses nested receipt snapshots. A synthetic deletion check confirmed the quoted transcript does not survive in finish/reply receipts. |
| Honest demo and listening behavior | `mentor/rehearsals.py:264` explicitly marks feedback unavailable and returns no action list. `:357` labels demo lines as authored. `agent/prompts/rehearsal.md` constrains intensity and forbids personality diagnosis, fabricated observations, and predicted real-counterpart reactions. |

Paths in this table are relative to `src/assistant/`.

## Verification

Read the complete C3 service/models/schema/prompts and `tests/test_communication_rehearsals.py`, plus the narrowly affected integration regions listed above, route registration, and app recovery order. The committed rehearsal test file covers dedicated scope, reply replay, role bypass, six-turn boundary, linked continuation, streamed cancellation, tool rejection, unavailable/listening debrief, restart recovery, route validation/gating, finish/start race, budget refusal, stop/care, and export/delete/restore. The coordinating agent separately reported 62 focused conversation/mentor/lifecycle/rehearsal tests passing; that run was not repeated in this review.

Ran one additional synthetic test to cover the specific remaining privacy questions:

```text
PYTHONPATH=/private/tmp/my-assistant-companion-resume/src \
UV_CACHE_DIR=/tmp/companion-uv-cache \
uv run --no-sync pytest -q /tmp/test_c3_review_boundaries.py

1 passed in 0.73s
```

It confirmed that direct owner memory writes reject rehearsal thread/message provenance and supporting refs; a later ordinary mentor model request contains no fictional transcript sentinel; and deleting a finished rehearsal thread removes its rehearsal/turn records and private quotations from operation receipt snapshots. The test uses a temporary database and scripted model. Its scratch file is not part of the repository.

## Limits and follow-up

No source changes, paid calls, owner data access, external sends, commits, full-suite runs, or URL tests were performed by this reviewer. CodeGraph tools were unavailable in the review harness, so the assigned source files were read directly.

Live counterpart usefulness, intensity calibration, and how listening mode feels to the owner remain unassessed. Prompt constraints and fake-model checks cannot establish those qualities. C4/C5 browser integration, real-provider evaluation under an owner-approved numeric cap, and whole-app release acceptance remain separate work. The scratch privacy test would be useful to retain as a repository regression test, but its absence is not an observed implementation defect.
