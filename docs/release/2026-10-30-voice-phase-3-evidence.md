# Live Voice Mode Phase 3: Hybrid Input & Rich Spoken Replies — 30 October 2026

Voice phase 3: combines hands-free listening with instant text/dictation input (WhisperFlow, macOS dictation), renders rich code examples and markdown on screen, and selectively speaks conversational prose while silently skipping code blocks. Zero paid API costs; all speech processing remains private and local.

## What it does

- **Hybrid Input in Live Voice:** The live voice panel now contains a text input field alongside the audio level indicator. You can speak into the microphone (local Whisper STT), or dictate with WhisperFlow / macOS native dictation, or type directly into the field. Pressing Enter or tapping **Send** immediately dispatches the turn as a spoken turn (`spoken: true`) without requiring audio upload or local model transcription overhead.
- **Rich Spoken Replies (Default):** In live voice mode, the assistant no longer suppresses code blocks, lists, or markdown formatting. It writes comprehensive, structured responses that render cleanly in the conversation with syntax highlighting.
- **Silent Code Skipping:** While reading the streaming reply sentence-by-sentence, the TTS pipeline reads only the conversational prose. Fenced code blocks are skipped silently—no awkward `"Code shown on screen"` auditory announcements. You hear the explanation while reading the code on screen.
- **Configurable Response Style:** In Settings > Voice > Live Voice, you can choose between:
  - **Rich (Default):** Code and markdown render on screen; explanations are read aloud.
  - **Conversational:** Short, audio-first turns without code or lists (Phase 2 legacy behavior).
- **Smooth Viewport Following:** During live voice streaming, the conversation view automatically scrolls to keep new code examples and markdown sections in view as they are spoken.

## Changes

- **Backend:**
  - Migration 1220 (`voice_settings.live_mode TEXT NOT NULL DEFAULT 'rich'`).
  - `VoiceSettings.DEFAULTS` updated with `"live_mode": "rich"`.
  - `PutVoiceSettings` accepts `live_mode: Literal["rich", "conversational"]`.
  - New prompt `src/assistant/agent/prompts/spoken_rich.md` instructing the model to explain for the ear while rendering code and visual artifacts on screen.
  - `spoken_text(role, mode)` in `prompts/__init__.py` dynamically selects `spoken_rich.md` when `mode == "rich"`.
  - `TurnHandle.build_request()` checks the owner's `live_mode` preference when constructing the volatile spoken system block.
  - `src/assistant/voice/speech.py`: `speakable()` strips code blocks cleanly without leaving dummy announcement text.
- **Web Client:**
  - `web/src/features/conversation/speechText.ts`: `case "code"` returns `""` for silent code skipping.
  - `web/src/features/voice/speakAsWritten.ts`: `nextPiece()` transitions seamlessly past closed code blocks without emitting audio tokens.
  - `web/src/features/voice/useLiveVoice.ts`: added `sendText(text)` action to dispatch spoken turns directly.
  - `web/src/features/voice/LivePanel.tsx`: added `.live-input-row` with text input and submit button, responsive on mobile and desktop.
  - `web/src/features/voice/live-voice.css`: styled the input row with accessibility states.
  - `web/src/api/voice.ts`: updated `VoicePreferences` contract and validator for `live_mode`.
  - `web/src/features/settings/SpeechSettings.tsx`: added "Response style" dropdown under Live Voice settings.

## Verification & Checks

- **Backend Tests:**
  - `uv run pytest -q tests/test_voice.py tests/test_live_voice.py`: 14 passed.
  - Migration 1220 verified: default `"rich"`, persists `"conversational"`, rejects invalid values with 422.
  - Spoken prompt selection verified: `spoken_rich.md` selected for `"rich"` mode, `spoken.md` for `"conversational"`.
  - Speech cleaning verified: `speakable()` strips code blocks without dummy announcements.
  - `uv run ruff check`: clean on all modified files.
- **Frontend Tests & Build:**
  - `npm --prefix web run typecheck`: clean TypeScript check with 0 errors.
  - `npm --prefix web test -- --run voice SpeechSettings speakAsWritten LiveVoice`: 41 passed across all 6 test suites.
  - Hybrid text submission tested: `LiveVoice.test.tsx` verified direct text dispatch with `spoken: true` and reply playback.
  - Silent code skipping tested: `speakAsWritten.test.ts` verified closed code blocks produce no audible text.
  - Settings UI tested: `SpeechSettings.test.tsx` verified `live_mode` persistence and draft restoration.
  - `npm --prefix web run build`: production bundle built successfully in 171 ms.

