# Independent combined consolidation review

Reviewed immutable integration HEAD `21b5c1597ef86811ec7436131e2b67d2451b3895` against companion baseline `59f72522a6219a3e4be7c81a5faf2a4526eb5ccf`, plus README, original review brief, consolidation plan, 31 October review reports and voice correction evidence. Read-only review; only this scratch report was written. No owner data, real microphone or external provider was accessed. No subagents spawned.

**Verdict at reviewed HEAD: fix the following two P2 regressions before local main.** No new P1 issue found. Both were sent to the integration owner and voice implementer for correction. This report does not claim those later changes are accepted.

## Required corrections

### P2 — Successful microphone retry leaves an already-sent transcript in the message draft

Location: `web/src/features/conversation/ConversationView.tsx:196–198`.

The new retry cleanup uses `pending.spoken` as a draft-origin discriminator. Both microphone speech and hybrid typed messages set this flag. However, microphone send failures recover through `useLiveVoice.ts:269–271` into `ConversationView.tsx:113`'s ordinary `setDraft`, whereas hybrid typing uses the separate persistent live draft. With an initially empty ordinary draft, speak a message, have both transport attempts fail ambiguously, then click Retry unconfirmed message. The retry succeeds with the original request ID, but the branch at lines196–198 only clears the live draft. The sent transcript remains in the ordinary composer and persisted ordinary draft, making it appear unsent and offering an accidental duplicate submission. The previous ordinary-draft cleanup handled this scenario.

Correction: preserve explicit recovery origin or equivalent snapshot identity independently of the spoken prompt flag; remove only the recovered accepted snapshot while preserving unrelated/newer ordinary and live text. Regression should drive the microphone fake frames, ambiguous failures and explicit retry, checking accepted transcript disappears while preexisting ordinary content survives. Evidence in this review is the concrete source/control-flow path; implementer owns executable regression reproduction.

### P2 — Container-nested fenced code leaks into streaming speech

Location: `web/src/features/voice/speakAsWritten.ts:53` (range tracking at lines47–64).

The replacement fence tracker recognizes only a top-level opener preceded by up to three spaces. Valid Markdown fences inside blockquotes or list items are ignored. A sentence boundary inside the code then advances the streaming offset into the block; parsing the next slice loses the original opener and speaks code. This regresses the original triple-backtick tracker's protection for quoted triple-backtick fences, and undermines the newly enabled rich response mode.

Executed the actual checked-in TypeScript helpers in memory with installed TypeScript, marked and jsdom (no source writes):

```text
initial = 'Before.\n> ```python\n> # A comment.\n> print("secret");\n'
nextPiece(initial,0,false)
=> { speech: 'Before.', next: 35 }
full = initial + '> ```\nAfter.'
nextPiece(full,35,true)
=> { speech: 'print("secret");\n\nAfter.', next: 66 }
```

A list item followed by a blank line and a four-space-indented fenced block similarly spoke `print("secret");` after advancing inside the block. Correct container-aware range tracking so streaming pieces never start within any renderer-recognized fenced block. Test streamed quoted and list-nested triple/tilde/long fences with interior sentence boundaries. Backend `speakable` also uses a top-level-only recognizer and merits corresponding nested-fence sanitation coverage when repairing this contract.

## Accepted integration areas

- Migration1300 is unique. The transactional old Gemini1220voice-only reclassification allows companion1220to run without dropping voice settings; the existing migration fixture checks fresh, main, companion and Gemini upgrade/restart plus unrecognized-shape rollback and foreign-key integrity. No additional concrete migration regression found.
- Grouped navigation includes Talk, newer map/topic wiring remains, main's sole-workspace selection survives, and Today retains AskBox, SessionCard, 30-minute initial minutes and empty-hidden active-project behavior.
- Today now shares suggestion read ownership, invalidates obsolete reads around writes and retains stable workspace component identity. Material keeps SourcesView/form ownership mounted and gates its empty state on confirmed source collection state. No additional concrete merge defect found in these changed paths.
- Environment dependency links are removed from tracked product state without changes to their targets.

## Evidence and residual limitations

CodeGraph index health was checked (1,013 indexed files); review used the supplied immutable delta and targeted reads of the changed files. The only independent executable probe was the actual helper reproduction above. Coordinator-reported full web673/build and ongoing backend checks were not represented as independently rerun here. Prior companion review conclusions remain scoped to their original work; this pass reviewed the integration delta rather than reopening that implementation.

Real audio, physical devices, live provider quality/cost, arbitrary Markdown conformance, complete browser/assistive-technology coverage and owner database migration were not certified. These are separate delivery limits; the two established regressions above are required corrections, not merely uncertified scenarios.

## Correction follow-up — accepted through ee6e7bf

**Final scoped verdict: ready for local main, subject to the integration owner's final full-suite checks. Both required P2 findings are closed.** Independently reviewed immutable `21b5c15..e3aae29` and `e3aae29..8076851`, then the mixed-container follow-up frozen as `ee6e7bf139df151fd6086673d220eadeeb8c72ad`. No further concrete blocker found in those correction deltas. Original finding text above remains historical evidence for the reviewed pre-fix snapshot.

- **Microphone recovery accepted (`e3aae29`):** pending-send records now persist the exact ordinary-draft before/after snapshot independently of the spoken prompt flag. This metadata survives uncertain retries and remount. Accepted retry restores prior ordinary content only when the current ordinary draft exactly matches the recorded recovery snapshot, preserving later edits; typed live snapshots retain their separate cleanup. Independently ran `uncertainSend.test.ts` and `LiveVoice.test.tsx` on Node24.13.0: **29 tests passed, two files,7.49s**. Source review found no new recovery-origin or pending-identity defect.
- **Nested code protection accepted (`8076851` plus `ee6e7bf`):** scanners now account for quote depth, list content indentation, matching fence character/length and container exit. Streaming speech strips code ranges using the complete document's context before parsing the prose slice. The first nested correction still missed a fence opened as `- > ```python`; independent helper execution established that remaining case and the implementer repaired it in the follow-up. Re-executing that exact probe now returns initial offset8 and remaining speech only `After.`. The additional mixed quote/list tests cover triple, tilde and four-backtick fences. Following prose survives explicit fence closure and tested unfinished-container exits; no new prose-suppression defect found in this scoped review.

Independent final targeted verification: **29 streaming-fence TypeScript tests passed (623ms)** and **31 backend `tests/test_voice.py` tests passed (1.37s)**. Backend was run with `PYTHONPATH=/private/tmp/my-assistant-consolidation/src` and bytecode/cache writes disabled, ensuring the integration source rather than the editable environment's original checkout was imported. The initial default-Node frontend run had unavailable localStorage/cleanup errors; the Node24rerun above is the valid result. An initial plain virtual-environment backend run resolved the original editable checkout and was discarded; only the explicit-PYTHONPATH run is evidence here.

No owner data, microphone, provider call, tracked source edit or additional agent delegation was used by this reviewer. Arbitrary Markdown conformance, real audio/device behavior and final broad regression certification remain the separately stated delivery limits; they are not unresolved instances of the two concrete findings.

## Test synchronization follow-up — accepted 4d9e31c

Read-only review of `ee6e7bf..4d9e31c` accepts this test-only correction and its evidence note. Production code is unchanged. The live uncertain-retry test now uses manual fake SSE to distinguish accepted-send draft cleanup from later terminal-state availability, rather than waiting for an unrelated word-by-word automatic reply under full-suite load. It retains request identity, spoken flag, ordinary-draft preservation, live-snapshot removal and eventual enabled Start assertions, and adds the explicit pre-terminal disabled assertion. No timeout increase or loss of contract coverage identified. The integration owner's final full-web rerun remains the acceptance check for this test-only commit; previously verified production behavior at ee6e7bf remains applicable. No new blocker found.
