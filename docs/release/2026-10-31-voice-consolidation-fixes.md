# Voice consolidation correctness fixes — 31 October 2026

Scope: correctness repairs identified in [the independent voice review](../review/2026-10-31-voice-consolidation-review.md), applied only in the writable consolidation checkout. Original Gemini, companion and UI checkouts, credentials, owner databases and microphones were not touched. Existing companion/rehearsal behavior and merged UI layout are retained. The owner explicitly authorized this consolidation despite older proposed-status language.

## Findings and repairs

- **P1, replacement lost while a reply streams:** the turn owner now tracks running state synchronously and returns successful stop confirmation only after both HTTP acknowledgement and a terminal stream event. Typed replacement waits for confirmation before starting another turn. A refusal, missing terminal event (five-second confirmation timeout), End or a changed session retains the draft and prevents automatic replacement dispatch. The held-stream regression acknowledges stop before emitting terminal SSE, verifies no early replacement, then observes one accepted spoken replacement, actual synthetic audio playback and return to listening.
- **P1, false send ignored:** `sendText` awaits acceptance, reports failure and ends live mode without clearing its draft. Exceptional results also preserve text. Only the accepted snapshot is cleared; session/utterance checks invalidate stale transcription, command and send completions. Explicit uncertain retry retains the original request ID, role, spoken flag, speech duration and rehearsal revision, including after remount. Older pending records without spoken metadata remain ordinary typed requests rather than being silently reinterpreted. There is no automatic queue of a new paid turn after an ambiguous result. Existing same-request transport retry behavior is unchanged.
- **P1, migration collision:** root owns the database repair and its disposable upgrade tests. Companion keeps migration 1220, voice uses consolidated step 1300, and legacy Gemini voice-only 1220 markers are recognized transactionally. This change set edits no migration code. Voice docs distinguish historical branch numbering/counts from consolidated results.
- **P2, IME Enter:** hybrid input honors composition events, native `isComposing` and legacy keyCode229. Enter used to confirm a candidate never submits; ordinary Enter after composition submits once.
- **P2, draft/idle loss:** hybrid text uses a distinct persistent per-thread live draft owned above the mounted panel. Typing renews the listening idle timer. End, timeout and remount preserve text; navigation/background use the same existing live shutdown and persistent-draft paths. A visible explicit restore action appends recovered live text to the ordinary draft, preserving that draft's existing content. Rejected live sends never write over the ordinary draft. An accepted explicit uncertain retry clears only its matching live snapshot, leaving the ordinary draft intact.
- **P2, streaming fence leakage:** streaming boundaries now track line-based matching tilde/backtick fences with sufficient closing length. Pieces never begin inside these blocks; code-only blocks can advance without producing audio. Tests cover streamed tildes, four-backtick fences, shorter embedded fences, complete code-only replies and an unfinished final block. Backend sanitization mirrors tilde/variable-backtick and unfinished-block behavior. The stale manual-read-aloud test expecting the removed announcement now checks its absence.
- **P2, cost/privacy claims:** release/spec/plan prose now says the built-in local speech path adds no required paid voice-provider API calls. The selected chat model can charge within existing spending controls. External dictation/browser voices may use network services and have their own charges/privacy settings. Historical Gemini verification is labeled historical; an old request-body-only test is no longer described as playback verification. Existing viewport following is described as existing behavior.

## RED evidence

All web commands used Node24 via `PATH=/Users/abhishekbarve/.nvm/versions/node/v24.13.0/bin:$PATH`. Python commands used `PYTHONPATH=/private/tmp/my-assistant-consolidation/src UV_CACHE_DIR=/tmp/companion-uv-cache uv run --no-sync`.

1. `npm --prefix web test -- --run LiveVoice speakAsWritten uncertainSend`: **6 failed, 22 passed** before production edits. Failures reproduced stop/replacement loss, false-send thinking loop, typing/idle draft loss, premature IME submission, tilde-fence offset advancement, and lost spoken retry metadata. The long-backtick streaming parameter already passed; the tilde case exposed the shared boundary bug. A later intermediate retry expectation used the wrong rehearsal field name; it was corrected to the existing API contract `rehearsal_expected_revision`, without changing that API contract.
2. `pytest -q tests/test_voice.py -k variable_fences`: **2 failed, 8 deselected** before sanitizer edits. Tilde code was read and four-backtick fences left stray markup.
3. Expanded affected-suite verification initially found **1 failed, 51 passed** because the inherited ReadAloud test still required “Code shown on screen.” The assertion was corrected to the new silent-code product behavior; the speech/code/URL content checks remain.
4. A targeted `LiveVoice -t 'clears only'` test then failed because explicit uncertain retry left the accepted live draft behind. The retry handler was repaired to clear only a matching accepted live draft, preserving ordinary text. This additional RED led to the final accepted-snapshot fix.

Transient logs are under `/tmp/voice-red.log`, `/tmp/voice-python-red.log` and `/tmp/voice-retry-red.log`; assertions live in the committed tests.

## Initial focused checks (commit 21b5c15)

- `npm --prefix web test -- --run LiveVoice speakAsWritten uncertainSend SpeechSettings voice.test ReadAloud`: **54 passed across 7 files**. This includes real fake-server SSE delivery, separate stop acknowledgement/terminal sequencing, held audio playback, stop refusal, missing-terminal timeout, End while stopping, rejected sends, explicit uncertain retry identity, IME, separate draft recovery/append, remount persistence, fence parsing, existing voice settings/API parsing and manual reading.
- `pytest -q tests/test_voice.py tests/test_live_voice.py`: **16 passed** on the consolidated schema. This includes owner settings persistence/validation, spoken prompt selection and sanitization.
- `npm --prefix web run typecheck`: passed.
- `ruff check src/assistant/voice/speech.py tests/test_voice.py`: passed.
- `git diff --check`: passed.

The root agent owns the final combined review, broader suites, build and migration-upgrade verification. These focused results are not a claim that every combined application path was retested.

## Modified files

- `web/src/features/voice/useLiveVoice.ts`, `LivePanel.tsx`, `speakAsWritten.ts` and their `__tests__/LiveVoice.test.tsx`, `__tests__/speakAsWritten.test.ts`.
- `web/src/features/conversation/useTurns.ts`, `ConversationView.tsx`, `speechText.ts`, `__tests__/uncertainSend.test.ts`, `__tests__/ReadAloud.test.tsx`.
- `src/assistant/voice/speech.py`, `tests/test_voice.py`.
- `docs/release/2026-10-30-voice-phase-3-evidence.md`, this report, `docs/superpowers/specs/2026-10-30-voice-phase-3-design.md`, `docs/superpowers/plans/2026-10-30-voice-phase-3.md`.

## Limits

No live model/provider, paid evaluation, physical microphone, external dictation application or real audio device was exercised. Audio playback is synthetic and microphone frames are test input. Storage uses the application's existing local draft mechanism and in-memory fallback when browser storage fails; persistence across browser processes still depends on usable browser storage. Stop confirmation deliberately fails closed when terminal delivery cannot be confirmed; text stays recoverable and the user must explicitly reconnect/retry. The follow-up tests include quoted, doubly quoted, list, nested-list, list→quote and quote→list→quote fences, plus lazy list continuation; this is targeted Markdown coverage, not exhaustive certification of every renderer extension or arbitrary container combination. Historical pre-upgrade voice settings drafts still use the existing strict base-equality recovery rule, so a draft missing new fields can be rejected as changed settings; saved settings and the new live-message drafts migrate independently.

## Combined-review follow-up: microphone retry cleanup

The combined review identified a distinction missed by the first fix: `spoken:true` identifies delivery, not the origin of a draft. Microphone failure recovery appends its transcript to the ordinary composer, whereas hybrid typing remains in its separate live draft. An accepted microphone retry previously left the appended transcript behind.

The pending request now persists a microphone recovery receipt with the exact ordinary draft before/after snapshots. Successful explicit retry removes only that unchanged recovery append, restoring unrelated ordinary text exactly. If the owner has edited the recovered draft in the meantime, it is retained rather than overwritten. Hybrid retry cleanup stays separate. The receipt survives further ambiguous retries and remount alongside request/spoken/rehearsal identity.

RED: `npm --prefix web test -- --run LiveVoice -t 'microphone transcript'` failed because the accepted transcript remained in `Unrelated ordinary text What is a mutex`. GREEN: `npm --prefix web test -- --run LiveVoice uncertainSend` passed **29 tests across 2 files**, including the original hybrid retry protections and a repeated-ambiguity/remount recovery-receipt check. Typecheck and diff whitespace checks passed. Files: `ConversationView.tsx`, `useTurns.ts`, their affected LiveVoice/uncertainSend tests and this evidence report. No provider, microphone, owner data or migration code was used.


## Combined-review follow-up: container-aware fenced speech

The combined review reproduced a triple-backtick regression in quoted and list-nested code. The first scanner recognized only top-level line markers; it could advance into a nested block, lose container context and read its code in the next audio piece. RED: `npm --prefix web test -- --run speakAsWritten` failed **2 nested-container cases**, and `pytest -q tests/test_voice.py -k nested` failed the corresponding **2 sanitizer cases**.

The streaming scanner now retains enclosing quote depth and list indentation, along with fence character/length. It excludes protected ranges using the original full-document context before parsing each spoken piece, so a chunk beginning after a list heading cannot reinterpret lazy code continuation as prose. Backend sanitization uses the same container/fence rules. Tests parameterize triple-backtick, tilde and four-backtick fences across quoted, doubly quoted, list and nested-list blocks. They also preserve prose after a blank-separated container exit and keep unindented lazy list continuation silent. An intermediate test incorrectly assumed an immediately unindented list line exited the code container; direct inspection of the installed Marked parser demonstrated lazy continuation, and the test/scanner were corrected to match actual rendered Markdown.

Final focused GREEN: `npm --prefix web test -- --run LiveVoice speakAsWritten uncertainSend SpeechSettings voice.test ReadAloud` passed **71 tests across 7 files**; `pytest -q tests/test_voice.py tests/test_live_voice.py` passed **31 tests**. Typecheck, targeted Ruff and diff whitespace checks passed. Files: `speakAsWritten.ts`, `__tests__/speakAsWritten.test.ts`, `src/assistant/voice/speech.py`, `tests/test_voice.py` and this report. The root agent owns final full-suite/build rechecks after these follow-ups.


## Mixed-container correction and final frozen checks

Independent follow-up reproduced a mixed-container case (`- >` followed by indented `>`) that the first container scanner still missed. RED tests failed **6 TS cases and 6 backend cases**, covering list→quote and quote→list→quote with triple-backtick, tilde and four-backtick fences. The scanner now records quote depth after list indentation as well as quote depth before it, so matching continuation/closing lines retain their actual container order. Full-document protected ranges still prevent code being reinterpreted when a spoken slice loses its list heading.

GREEN: the same focused seven-file web command passed **77 tests**; the backend voice command passed **37 tests**. Typecheck, targeted Ruff and whitespace checks passed. The independent reviewer re-executed the original mixed-container reproduction (first offset8; following speech `After.`), ran the **29-case** streaming speech suite, and found no remaining concrete regression in the reviewed container correction. Arbitrary renderer extensions/platform behavior remain outside this synthetic coverage. Root will run final combined suites/build only after the final corrected commit is frozen.

## Final-suite test synchronization correction

The full web run at production commit `ee6e7bf` reported **695 passed, 1 failed**: the accepted-live-retry test timed out waiting for Start live voice to become available. Three focused reruns of the unchanged test passed. Inspection showed it waited for the full automatic fake reply to finish, although its subject was accepted-draft cleanup; that fake reply emits each word after a separate real timer. Those unrelated completion timers become sensitive to full-suite CPU load.

Only the test was changed: it now uses existing manual fake SSE, asserts the retry is accepted and its live draft disappears while Start live voice is still disabled, then emits a terminal event and retains the original enabled-button assertion. Request identity, `spoken:true`, ordinary-draft preservation and accepted-live-snapshot assertions remain. No production code, timeout or assertion was weakened. Three focused reruns passed after the correction; `npm --prefix web test -- --run LiveVoice uncertainSend` passed **29 tests**, and typecheck/diff checks passed. Root owns the final full web/build rerun; the ongoing full backend run remains valid for the unchanged production source.
