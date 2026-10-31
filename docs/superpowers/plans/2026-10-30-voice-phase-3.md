# Voice Mode Phase 3 (Hybrid Input & Rich Spoken Replies) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** Historical Gemini implementation checklist; owner has authorized consolidation and repairs. Some original checkboxes name tests or changes absent from that branch. The 31 October review and fix evidence supersede those completion claims and record actual checks.

**Goal:** Deliver Voice Phase 3: hybrid live voice input (typing/external dictation via WhisperFlow or macOS dictation alongside the microphone) and rich response rendering (full markdown/code rendered on screen while TTS speaks conversational prose and silently skips code blocks).

**Architecture:** Extend FastAPI voice settings and prompt assembly on the backend. Extend React `LivePanel`, `useLiveVoice`, and `speakAsWritten`/`speechText` on the web client. Retain the local speech server and browser TTS fallback. Local speech adds no paid voice-provider calls; selected chat models can cost money and external dictation/browser voice privacy depends on their configuration.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, Pydantic, pytest; React 18, TypeScript 5.6, Vite, Vitest.

**Spec:** `docs/superpowers/specs/2026-10-30-voice-phase-3-design.md`.

---

The original Gemini implementation used voice migration 1220. Consolidation reserves companion step 1220, assigns voice step 1300, and recognizes legacy Gemini’s voice-only 1220 shape transactionally. Original reported test counts remain historical branch results.

## Global Constraints

- Zero paid provider/cloud voice API calls. The built-in path uses local mlx-audio Whisper/Kokoro when configured locally. Browser speech and external dictation may use network services; this app cannot promise their processing is local.
- Cloud TTS (OpenAI `tts-1`, Deepgram) is deferred to a future phase per owner decision.
- All live voice turns must retain `spoken: true` in SQLite (`turns.spoken`), ensuring consistency for conversational context, delivery tracking, and interview feedback.
- Do not modify or bypass existing database transactions, owner context checks, or workspace isolation.
- Preserve backward compatibility for existing voice settings; older databases must cleanly migrate to consolidated voice migration 1300 with default `'rich'` mode.
- Speech sanitization must silently skip fenced code blocks without speaking `"Code shown on screen"`. Inline code remains speakable.

---

## Review Focus

1. **Hybrid Input Concurrency:** Dictating or typing into `LivePanel` while the microphone segmenter is active must not trigger duplicate turn submissions, race conditions, or audio glitches.
2. **Silent Code Skipping:** Code blocks in streamed replies must be visually rendered completely with syntax highlighting, while the TTS pipeline skips them cleanly without awkward pauses or dummy audio tokens.
3. **Prompt Integrity:** `spoken_rich.md` must preserve conversational tone and natural end-of-turn cues while permitting comprehensive technical explanations and code snippets.
4. **Settings Parity:** Switching between `'rich'` and `'conversational'` mode must immediately alter prompt selection for subsequent spoken turns without requiring server restarts.

---

## Implementation Tasks

### Task 1: Backend Data Model & Settings Migration

**Files:**
- Modify: `src/assistant/core/migrations.py`
- Modify: `src/assistant/voice/settings.py`
- Modify: `src/assistant/voice/routes.py`
- Test: `tests/test_voice_settings_migration.py` (or existing `tests/test_voice.py`)

- [x] Write a failing test in `tests/test_voice.py` verifying consolidated voice migration 1300 adds `live_mode` to `voice_settings`, defaults to `'rich'`, and `GET /voice` + `PUT /settings/voice` accept and persist `live_mode` (`"rich"` | `"conversational"`).
- [x] Run `uv run pytest -q tests/test_voice.py` and confirm failure.
- [x] Add consolidated voice migration 1300 to `src/assistant/core/migrations.py`:
  ```sql
  ALTER TABLE voice_settings ADD COLUMN live_mode TEXT NOT NULL DEFAULT 'rich';
  ```
- [x] Update `src/assistant/voice/settings.py`:
  - Add `"live_mode": "rich"` to `DEFAULTS`.
  - Include `"live_mode"` in `COLUMNS`.
- [x] Update `src/assistant/voice/routes.py`:
  - Add `live_mode: Literal["rich", "conversational"] | None = Field(default=None)` to `PutVoiceSettings`.
- [x] Run `uv run pytest -q tests/test_voice.py` and confirm all tests pass.

---

### Task 2: Prompt Engineering & Selection for Rich Spoken Mode

**Files:**
- Create: `src/assistant/agent/prompts/spoken_rich.md`
- Modify: `src/assistant/agent/prompts/__init__.py`
- Modify: `src/assistant/conversations/service.py`
- Test: `tests/test_spoken_prompts.py`

- [x] Write a failing test verifying that `spoken_text(role, mode)` selects `spoken_rich.md` when `mode == "rich"` and `spoken.md` when `mode == "conversational"`. Verify `TurnHandle` applies `spoken_rich` when the owner's voice setting is `"rich"`.
- [x] Run `uv run pytest -q tests/test_spoken_prompts.py` and confirm failure.
- [x] Create `src/assistant/agent/prompts/spoken_rich.md` guiding the model to write for the ear while rendering complete code and structured visuals on screen.
- [x] Update `src/assistant/agent/prompts/__init__.py`:
  - Update `spoken_text(role: str, mode: str = "rich") -> str` to return `spoken_rich` when `mode == "rich"` (and `role != "interviewer"`).
- [x] Update `src/assistant/conversations/service.py`:
  - In `TurnHandle.request()`, inspect owner voice settings (via `VoiceSettings.get(self.ctx)`) when `self.spoken` is True, passing `live_mode` to `spoken_text()`.
- [x] Run `uv run pytest -q tests/test_spoken_prompts.py` and confirm all pass.

---

### Task 3: TTS Silent Code Skipping (Backend & Frontend)

**Files:**
- Modify: `src/assistant/voice/speech.py`
- Modify: `web/src/features/conversation/speechText.ts`
- Modify: `web/src/features/voice/speakAsWritten.ts`
- Test: `tests/test_voice.py`
- Test: `web/src/features/conversation/__tests__/speechText.test.ts`
- Test: `web/src/features/voice/__tests__/speakAsWritten.test.ts`

- [x] Write failing tests in `speechText.test.ts` and `speakAsWritten.test.ts` asserting that fenced code blocks produce empty speech `""` rather than `"Code shown on screen"`, and that `nextPiece()` transitions cleanly past closed fences without dummy speech.
- [x] Write failing test in `tests/test_voice.py` verifying `speakable()` in Python strips code blocks cleanly without leaving `(code shown on screen)`.
- [x] Update `src/assistant/voice/speech.py`:
  - In `speakable(text)`: replace `re.sub(r"```.*?```", " (code shown on screen) ", text, flags=re.S)` with a clean whitespace replacement `re.sub(r"```.*?```", " ", text, flags=re.S)`.
- [x] Update `web/src/features/conversation/speechText.ts`:
  - Change `case "code": return "\nCode shown on screen.\n";` to `case "code": return "";`.
- [x] Update `web/src/features/voice/speakAsWritten.ts`:
  - Ensure `nextPiece()` advances `next` past closed code fences without returning speech when the segment only contained code.
- [x] Run `uv run pytest -q tests/test_voice.py` and `npm --prefix web test -- speakAsWritten speechText` and confirm all pass.

---

### Task 4: Hybrid Input in `LivePanel` & `useLiveVoice`

**Files:**
- Modify: `web/src/features/voice/useLiveVoice.ts`
- Modify: `web/src/features/voice/LivePanel.tsx`
- Modify: `web/src/features/voice/live-voice.css`
- Test: `web/src/features/voice/__tests__/LiveVoice.test.tsx`

- [x] Write a failing test in `web/src/features/voice/__tests__/LiveVoice.test.tsx`:
  - Assert `sendText(text)` can be called while live voice is listening.
  - Assert it silences the speaker/segmenter, sets phase to `"thinking"`, dispatches the turn with `spoken: true`, and speaks the resulting streaming reply.
- [x] Update `web/src/features/voice/useLiveVoice.ts`:
  - Implement `sendText = useCallback((text: string) => { ... })`.
  - Abort active speaker if any, reset segmenter, move to `"thinking"`, set `awaiting.current`, and invoke `options.send(text.trim(), undefined)`.
  - Expose `sendText` in the return object of `useLiveVoice`.
- [x] Update `web/src/features/voice/LivePanel.tsx`:
  - Add text input field with placeholder `"Type or dictate with WhisperFlow / Mac STT..."`.
  - Add "Send" button and Enter key submit handler.
  - Disable input during `"thinking"` or `"starting"`, but keep it responsive during `"speaking"` (so typing/submitting interrupts and starts a new turn).
- [x] Update `web/src/features/voice/live-voice.css`:
  - Add styles for `.live-input-row`, `.live-text-input`, and submit button for both desktop and mobile viewports.
- [x] Run `npm --prefix web test -- LiveVoice` and confirm all pass.

---

### Task 5: Voice Settings UI & Conversation View Integration

**Files:**
- Modify: `web/src/api/voice.ts`
- Modify: `web/src/features/settings/SpeechSettings.tsx`
- Modify: `web/src/features/conversation/ConversationView.tsx`
- Test: `web/src/api/voice.test.ts`
- Test: `web/src/features/settings/__tests__/SpeechSettings.test.tsx`

- [x] Write a failing test in `web/src/api/voice.test.ts` and `SpeechSettings.test.tsx` asserting `live_mode` is parsed in `VoicePreferences`, defaults to `"rich"`, and can be toggled to `"conversational"`.
- [x] Update `web/src/api/voice.ts`:
  - Add `live_mode: "rich" | "conversational"` to `VoicePreferences` and `LIVE_DEFAULTS`.
- [x] Update `web/src/features/settings/SpeechSettings.tsx`:
  - Inside the Live Voice `<fieldset>`, add a selector for `live_mode` with options:
    - `"rich"`: "Rich (Default: code & markdown rendered on screen, only prose spoken)"
    - `"conversational"`: "Conversational (Short, audio-first replies without code)"
- [x] Update `web/src/features/conversation/ConversationView.tsx`:
  - Ensure auto-scrolling during live voice streaming keeps new markdown and code blocks in view as they render.
- [x] Run `npm --prefix web test -- voice SpeechSettings` and confirm all pass.

---

### Task 6: End-to-End Verification & Health Checks

- [x] Run full backend test suite:
  ```sh
  uv run pytest -q tests/test_voice.py tests/test_live_voice.py
  uv run ruff check src tests
  ```
- [x] Run full frontend test suite and type check:
  ```sh
  npm --prefix web run typecheck
  npm --prefix web test -- --run
  npm --prefix web run build
  ```
- [x] Verify live mode walkthrough (via simulated test or browser) demonstrating hybrid input, rich markdown streaming, and silent code skipping.
- [x] Prepare release evidence note in `docs/release/` documenting Phase 3 verification results.

