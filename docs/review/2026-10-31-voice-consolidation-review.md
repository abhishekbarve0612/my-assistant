# Gemini voice phase 3 correctness review

Reviewed commit `c290924ba2822c176dfaf218b023e77252f5f87a` against base `3600cb1fe6757f2033c09d555ac1ed897649982f`. Review is read-only against `/Users/abhishekbarve/experiments/my-assistant`; all paths below are relative to that checkout. The full supplied patch, requirements, evidence, README and old review brief were read. Current owner authorization supersedes the historical proposed-status wording.

**Verdict: fix before consolidation.** Settings and prompt wiring are small and coherent, but the advertised hybrid interruption loses replacement messages, failed submissions do not recover, and live input lacks existing composer safeguards. Migration numbering also requires integration repair. No cloud providers, microphone, owner database, credentials, or broad suites were used.

## Prioritized findings

### P1 — A typed interruption drops the replacement turn while generation is active

**Locations:** `web/src/features/voice/useLiveVoice.ts:322-328`; supporting `web/src/features/conversation/ConversationView.ts:101-102`, `web/src/features/conversation/useTurns.ts:207-209,262-269`, `web/src/features/voice/LivePanel.tsx:26-27`.

The new input is deliberately enabled during `speaking`. If a reply is still streaming, `sendText` invokes the fire-and-forget `stopReply()` and immediately invokes `send`. `turns.stop()` first awaits the server; its running state only clears after the stream terminal event. The immediately invoked `turns.send` therefore sees its current closure's non-null `running` and returns false without posting any new turn. LivePanel clears the text unconditionally. The old turn stops but the requested clarification disappears, and `awaiting.before` continues pointing to the old reply. This is the normal advertised “type while speaking” path whenever speech overlaps generation, not a rare timing race.

**Remedy:** make replacement submission wait for confirmed terminal state and a refreshed send path, or centralize stop-and-replace in the turn owner with a queue. Simply awaiting the stop HTTP request is insufficient if the terminal event/state update has not been observed. Preserve the replacement draft until accepted; surface stop failures without attempting a conflicting turn.

**Regression:** hold a real fake-server stream open while TTS plays; type a replacement and submit. Delay stop acknowledgement and terminal SSE separately. Assert exactly one stop, then exactly one accepted replacement turn with `spoken:true`, no duplicate generation, no text loss, replacement audio playback, and eventual listening. Also cover TTS continuing after generation has already completed (no stop needed).

### P1 — Rejected text submissions leave live mode waiting forever and discard the draft

**Locations:** `web/src/features/voice/useLiveVoice.ts:318-328`; `web/src/features/voice/LivePanel.tsx:23-27`.

The send contract is `Promise<boolean>`, but the new action ignores its result and does not use `onUnsent`. A definitive refusal (budget/model unavailable, validation error), conflicting/pending send, or conversation-load guard returns false. No new assistant reply appears, so the hook remains `thinking`, input is disabled, and the text was already cleared. For definite failures useTurns clears its pending record, so even that recovery copy is absent. By contrast the microphone path at `useLiveVoice.ts:267-269` explicitly restores words and ends with an actionable unsent notice. Ambiguous failures retain an existing pending record but still strand the live loop.

**Remedy:** await acceptance, restore through `onUnsent`/shared draft and transition to the existing unsent state on false; handle exceptional rejection too. Tie completion to the submission generation/session so a late failure cannot end a later session or overwrite newer text. Clear only the accepted snapshot, not edits made while waiting.

**Regression:** synthetic send results false for budget refusal, too-long input, pending-send conflict and offline ambiguity; assert no permanently thinking loop, draft retained, actionable recovery, and safe retry without duplicate turns. Preserve `spoken:true` during any retry of a pending live submission (existing generic pending-send data currently does not retain that flag).

### P1 integration — Voice migration 1220 collides with companion migration 1220

**Location:** `src/assistant/core/migrations.py:2235-2240`; migrator `:2253-2266`.

Companion already reserves 1220. Keeping both entries is invalid: a clean database attempts two schema_version inserts for one primary key and rolls the transaction back; a database already recording 1220 skips both corresponding entries and can lack the voice column. VoiceSettings then selects `live_mode` and fails. This collision is known to the consolidating agent and must be resolved centrally.

**Remedy:** allocate a unique voice migration after the consolidated maximum. Establish whether either branch schema has ever been used on owner data before choosing compatibility handling; do not silently treat the same version as both shapes. Update evidence/spec numbering to the actual integration migration.

**Regression:** disposable fresh consolidated database, pre-voice base upgrade, companion-upgraded database, and a disposable Gemini-1220 database shape if that shape is supported. Assert all intended tables/columns plus one row per migration; restart migration idempotently. No owner database is needed.

### P2 — Enter during IME composition prematurely submits incomplete text

**Location:** `web/src/features/voice/LivePanel.tsx:54-57`.

Enter is submitted without testing `event.nativeEvent.isComposing` or keyCode 229. Hindi/Japanese/Chinese and other composition input uses Enter to confirm candidates; this instead sends the current intermediate text and clears the field. The ordinary composer already has the correct composition guard at `ConversationView.tsx:178-181`.

**Remedy:** share the ordinary composer's Enter/composition behavior; ensure form implicit submit cannot bypass composition protection.

**Regression:** compositionstart/change/Enter with isComposing and legacy229: zero submissions and retained text; compositionend followed by ordinary Enter: one complete turn. Cover Send button separately.

### P2 — Unsubmitted hybrid text disappears when live mode ends

**Locations:** `web/src/features/voice/LivePanel.tsx:18`; conditional mounting in `web/src/features/conversation/ConversationView.tsx`; persistent ordinary draft at `ConversationView.tsx:77-80`.

Hybrid input lives only in LivePanel useState. End live voice, automatic quiet timeout, hidden/background shutdown, or navigation unmounts that panel and discards unsent typing/dictation. Typing also never resets the microphone-only idle timer, so someone quietly composing can lose their in-progress message at the default35s timeout. The ordinary composer and microphone onUnsent path preserve drafts, making this a regression specific to the new alternate input.

**Remedy:** store the live text in a per-thread draft owned above LivePanel (or a distinct persistent live draft), and transfer/preserve it on all exit reasons. Decide whether keyboard activity resets idle; at minimum never destroy text when timeout ends live mode. Keep an existing ordinary draft intact when merging recovered live text.

**Regression:** type without submitting, then End, idle timeout, background, navigation/reopen and refresh. Recover the exact text with no turn sent, retaining any preexisting ordinary draft. Distinguish accepted from rejected/in-flight snapshots.

### P2 — Valid tilde-fenced code can be spoken from the middle during streaming

**Location:** unchanged helper `web/src/features/voice/speakAsWritten.ts:19-28,37`, newly relied upon for rich default replies; backend sanitizer `src/assistant/voice/speech.py:63` recognizes only triple backticks too.

The new rich default explicitly permits fenced code and claims all fenced code is silent. nextPiece identifies only literal triple backticks; marked supports tilde fences. A sentence boundary inside a tilde code block advances the raw offset into the block while speechText suppresses that initial code fragment. The following chunk begins mid-code, loses its fence context and is spoken as prose. This is an existing helper limitation newly exposed by broadly enabling rich code responses; it is not a newly edited helper implementation.

**Focused synthetic reproduction executed:** transpiled the actual checked-in `speechText.ts` and `speakAsWritten.ts` in memory with installed TypeScript, marked and jsdom (no source writes, no providers):

- Initial stream: `Here is code.\n~~~python\n# Internal comment.\nprint("secret");\n`
- `nextPiece(initial,0,false)` returned `{speech:"Here is code.",next:44}` (offset is inside the code block).
- Append `~~~\nDone.`; `nextPiece(full,44,true)` returned speech **`print("secret");`**, proving code is sent for audio while the intended trailing `Done.` is swallowed as the suffix is parsed as a new open fence.

**Remedy:** track Markdown fence state using matching character/length and line position, or share parser-aware block ranges; never advance a speech offset into a code block. Support tilde and longer backtick fences and incomplete final blocks. Align server sanitization or document its narrower plain-text contract.

**Regression:** streamed tilde blocks with sentence punctuation in comments, multiline code, open/closed/final chunks, backtick fences of varying lengths, embedded shorter fences, and prose on both sides. Assert every prose sentence once and no code speech. Existing test changes cover only one short triple-backtick example.

### P2 documentation — Release evidence claims zero paid API cost for a path using ordinary chat models

**Location:** `docs/release/2026-10-30-voice-phase-3-evidence.md:3`, specification `docs/superpowers/specs/2026-10-30-voice-phase-3-design.md:10`.

The typed voice route reaches the ordinary turn/provider pipeline. Local STT/TTS does not make a paid chat model free. README explicitly describes live paid providers and spending limits. External dictation tools and browser voices are also outside this patch's control, so the unqualified assertion that all speech processing is private/local cannot be guaranteed for those paths.

**Remedy:** say no paid speech-provider calls are introduced by the built-in local speech path; chat model charges follow the selected model and existing budgets. State that external dictation/browser speech privacy and charges depend on their configuration. Do not imply WhisperFlow/macOS dictation is forced local by this code.

**Regression:** documentation review only; no paid evaluation required.

## Positive checks and limits

- `live_mode` is included in DEFAULTS/COLUMNS, API Literal validation and web parsing; missing values from old server payloads default rich. Sparse settings PUT preserves mode, and null treatment follows existing nonnullable-setting behavior. Owner scoping stays on `ctx.owner_id`.
- Prompt selection is read on every spoken build request; ordinary typed turns do not gain spoken guidance. Interviewer retains its specialized spoken prompt regardless of rich/conversational mode. This is intentional per plan; rich does not override interview tone. No live model output quality was verified.
- The plain Markdown read-aloud cleaner now silently omits marked code tokens for manual/automatic read-aloud too; this matches the specification's rich/default-everywhere wording. The server sanitizer's change removes the old announcement for closed triple-backtick blocks.
- Existing auto-follow at `ConversationView.tsx:152-154` already tracks streamed items. No new scroll implementation was needed; claims of newly changed scrolling overstate the patch, but the requested following behavior already exists and respects manual scrolling.
- Aborting an active transcription uses an AbortController; resetting segmenter removes current audio. A transport that honors abort should prevent its result from dispatching. There are no new tests exercising concurrent transcription completion, stale partials, stop completion, or late session callbacks. Replacements should invalidate utterance generations as well as abort transport when repaired.
- Old settings drafts without live_mode pass isPreferences but fail raw JSON base equality against normalized rich settings; they are discarded as “changed elsewhere.” This is a small upgrade compatibility limitation. Normalize old draft base/value using LIVE_DEFAULTS before equality if preserving pre-upgrade unsaved choices is required.

## Evidence accuracy and required focused validation

The newly added `LiveVoice.test.tsx:231-243` only checks a request body. Despite its title and evidence claim it does **not** assert TTS playback, thinking/speaking/listening recovery, microphone suppression or interruption. The old microphone test does assert playback but cannot validate this new path. The added settings test checks mode save; existing draft tests do not establish mode-specific draft restoration. Migration testing creates a fresh app rather than explicitly upgrading a preexisting populated settings schema. The plan lists additional tests/files and helper changes as completed that are absent from this patch.

I did not rerun broad suites or claim the branch's reported41/14 counts as independently verified. The one focused in-memory reproduction above succeeded and proves a concrete streaming failure. Before merging, add focused integration cases for the blocking hybrid lifecycle behaviors, composition and drafts, schema upgrades/collision, and fence boundaries; then rerun only affected voice/settings suites and typecheck in the integration checkout. Correct evidence to distinguish newly executed checks, inherited coverage, and untested real audio/provider behavior.
