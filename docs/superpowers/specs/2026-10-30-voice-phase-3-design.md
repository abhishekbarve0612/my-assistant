# Voice Mode Evolution — Phase 3 Specification (Hybrid Input & Rich Spoken Replies)

**Date:** 30 October 2026
**Status:** Implemented on the Gemini branch; owner-authorized consolidation and correctness repairs are recorded in the 31 October review/fix evidence. Historical proposed status is superseded by that explicit authorization.

---

## 1. Intent and Scope

Phase 2 delivered hands-free live voice conversations on the local Mac using local Whisper (STT) and Kokoro (TTS), using no paid speech-provider APIs when the configured speech server runs locally. Chat generation still uses the selected model and can incur charges within the existing spending limits. External dictation tools and browser voices may use network services under their own configuration; local privacy is not guaranteed by this application for those paths.

While functional, Phase 2 has two operational limitations:
1. **Audio-only input dependency:** All live input requires microphone capture, VAD segmentation, and local Whisper transcription. This introduces latency on every turn and prevents using high-speed dictation tools (macOS system dictation, WhisperFlow, or quick typed clarifications) directly in live mode.
2. **Text-flattening prompt restrictions:** When a turn is marked `spoken: true`, the current prompt (`spoken.md`) aggressively forbids code blocks, lists, and markdown structure ("no code unless asked", "plain sentences only"). Consequently, the visual display on screen is stripped of rich content. Unlike ChatGPT Voice Mode—which renders complete code examples and structured visuals on screen while reading only the conversational prose aloud—the current implementation reduces both voice and screen to plain text. Furthermore, when code does appear, the TTS reads aloud `"Code shown on screen"`, interrupting natural conversation.

### Phase 3 Goals:
- **Hybrid Live Input:** Enable direct text input within `LivePanel`. Users can dictate via external STT (WhisperFlow, macOS native dictation) or type short corrections without exiting live mode. Turns are submitted with `spoken: true` so the assistant continues speaking its replies.
- **Rich Reply Mode (Default Everywhere):** The model writes normal, rich markdown responses with complete code blocks and formatting. The web interface streams and renders the complete response visually, while the TTS pipeline selectively reads only the prose and **silently skips code blocks**.
- **Configurable Live Voice Mode:** Provide a setting (`live_mode`: `'rich'` | `'conversational'`), defaulting to `'rich'`.
- **Local Speech Without Required Paid Voice APIs:** Maintain the local speech server architecture without introducing required third-party paid APIs. Cloud TTS providers (e.g. OpenAI `tts-1`, Deepgram) are deferred to a subsequent phase.

---

## 2. Architecture & Data Contracts

```mermaid
flowchart TD
    subgraph Inputs ["Input Layer (Hybrid)"]
        A1["Microphone Capture\n(16 kHz frames)"] --> A2["Segmenter (VAD)"]
        A2 --> A3["WAV Clip"]
        A3 --> A4["/voice/transcribe\n(Local Whisper)"]
        A4 --> A5["Transcription"]
        B1["WhisperFlow / Mac STT / Typing"] --> B2["LivePanel Text Field"]
        B2 --> B3["sendText()"]
    end

    A5 --> C["useLiveVoice Loop\n(Turn Dispatch: spoken=True)"]
    B3 --> C

    subgraph LLM ["Model Generation"]
        C --> D["FastAPI /threads/{id}/turns"]
        D --> E["TurnHandle System Blocks\n(spoken_rich.md vs spoken.md)"]
        E --> F["LLM Streams Markdown Reply"]
    end

    subgraph Output ["Visual & Spoken Delivery"]
        F --> G["ConversationView\n(Rich Markdown & Code Rendering)"]
        F --> H["speakAsWritten (nextPiece)"]
        H --> I["speechText (Silent Code Skip)"]
        I --> J["/voice/speak\n(Local Kokoro TTS / Browser)"]
        J --> K["Streaming Audio Playback"]
    end
```

### 2.1 Database & Migrations

The consolidated schema uses migration 1300 to add `live_mode` to `voice_settings`:

```sql
-- Consolidated migration 1300 (original Gemini branch used 1220)
ALTER TABLE voice_settings ADD COLUMN live_mode TEXT NOT NULL DEFAULT 'rich';
```

- The original Gemini branch used version 1220 for this column. Consolidation reserves companion migration 1220 and transactionally recognizes the legacy Gemini voice-only marker before applying the companion schema and voice step 1300. Disposable upgrade tests cover both shapes; do not infer that historical branch tests used version 1300.
- Allowed values: `'rich'`, `'conversational'`.
- Default: `'rich'`.

### 2.2 Voice Settings Contracts

In `src/assistant/voice/settings.py`:
- `DEFAULTS`: add `"live_mode": "rich"`.
- `COLUMNS`: includes `"live_mode"`.
- `FLAGS`: unchanged (`live_mode` is a string column, not a boolean flag).

In `src/assistant/voice/routes.py`:
```python
class PutVoiceSettings(BaseModel):
    ...
    live_mode: Literal["rich", "conversational"] | None = None
```

In `web/src/api/voice.ts`:
```typescript
export interface VoicePreferences {
  ...
  live_mode: "rich" | "conversational";
}

export const LIVE_DEFAULTS = {
  ...
  live_mode: "rich",
} as const;
```

---

## 3. Detailed Component Specifications

### 3.1 Prompt Engineering & Spoken System Blocks

In `src/assistant/agent/prompts/`:
- Keep `spoken.md` as the prompt for `live_mode == "conversational"`.
- Add `spoken_rich.md` for `live_mode == "rich"`:
  ```markdown
  Live voice: the user is listening to your reply being read aloud as you write it, and they can see the screen. Write for the ear while taking advantage of the visual display.
  - Explain conversationally and naturally for the ear. Lead with the core concept, intuition, and concise spoken guidance.
  - When helpful, include complete code examples, structured lists, tables, or diagrams on screen. The audio reader will speak your prose explanations and silently skip fenced code blocks so the user can look at the code while listening.
  - Keep spoken paragraphs focused and natural. Don't recite code line-by-line; explain what the code accomplishes and point to it on screen ("As shown in the example below...").
  - Their message may come from speech-to-text (or external dictation), so expect misheard terms, phonetic spellings, missing punctuation, or conversational filler. Read for what they most likely meant.
  - End your turn naturally with one clear next step or question so they know it is their turn to reply.
  ```

In `src/assistant/agent/prompts/__init__.py`:
```python
def spoken_text(role: str, mode: str = "rich") -> str:
    if role == "interviewer":
        return prompt("spoken_interviewer")
    if mode == "conversational":
        return prompt("spoken")
    return prompt("spoken_rich")
```

In `src/assistant/conversations/service.py`:
`TurnHandle` retrieves the owner's `live_mode` from `VoiceSettings` (or defaults to `'rich'`) when constructing the volatile system block for `self.spoken`.

---

### 3.2 Silent Code Block Skipping in TTS

To prevent intrusive auditory interruptions while reading rich responses:

1. **Frontend Parser (`web/src/features/conversation/speechText.ts`):**
   ```typescript
   case "code": return ""; // Silently skip fenced code blocks
   ```
   Inline code (`` `expression` ``) continues to be spoken as words.

2. **Frontend Streaming Segmenter (`web/src/features/voice/speakAsWritten.ts`):**
   - In `nextPiece(markdown, from, final)`:
     When an unclosed line fence (tildes or backticks, with matching character and sufficient closing length) is encountered, the segmenter waits for the closing fence or final stream completion.
     Once closed, the code block produces `""` via `speechText`. The segmenter advances `next` past the code fence without queuing audible speech, seamlessly transitioning to the subsequent text sentence.

3. **Backend Push-To-Talk Sanitizer (`src/assistant/voice/speech.py`):**
   ```python
   def speakable(text: str) -> str:
       # Strip matching line fences (tilde or backtick), including an unclosed final block.
       ...
   ```

---

### 3.3 Hybrid Input in `LivePanel`

The `LivePanel` replaces the regular message composer while live voice mode is active. In Phase 3, it provides both hands-free voice detection and direct text submission:

1. **`useLiveVoice.ts` API Extension:**
   - Expose `sendText(text: string): Promise<boolean>`.
   - Behavior:
     - If audio is currently playing or thinking, abort the speaker and clear awaiting state.
     - Reset VAD segmenter to clean state.
     - Move phase to `"thinking"`.
     - Set `awaiting.current = { before: options.latestReply?.key ?? null, key: null }`.
     - If replacing an active reply, await successful stop acknowledgement and its terminal stream event before dispatching. A stop refusal/timeout keeps the replacement draft and does not queue a new turn.
     - Await `options.send(text.trim(), undefined)` with `spoken: true`; clear only the accepted draft snapshot. False/exceptional results preserve the per-thread live draft and end the live loop with an actionable notice.
     - Keep retry identity, spoken timing and rehearsal revision attached to the pending request, including after remount. Ambiguous submissions require an explicit retry.
     - Ignore stale transcription/command/send callbacks using session and utterance generations.
     - Stream and speak the incoming reply sentence-by-sentence, then return to `"listening"`.

2. **`LivePanel.tsx` UI Enhancement:**
   - Render a compact, accessible input row at the bottom of the panel:
     - Text input / single-line composer: `placeholder="Type or dictate with WhisperFlow/Mac STT..."`.
     - "Send" button (submits the entered text via `sendText`).
     - Enter key handler (submits non-empty text outside IME composition; handle isComposing and legacy keyCode229).
   - Store hybrid text in a separate per-thread persistent draft. Preserve it on End, idle timeout, background, navigation and remount. Typing renews the listening idle timer. Explicit restoration appends to an existing ordinary message draft without overwriting it.
   - Audio VAD indicator, phase status, "Interrupt", and "End live voice" buttons remain present and functional.
   - If user speaks into the microphone, VAD triggers as normal. If user dictates or types into the input box and hits Enter, the turn sends immediately without needing microphone activity.

---

### 3.4 Auto-Scroll & Viewport Smoothness

In `web/src/features/conversation/ConversationView.tsx`:
- When live voice is speaking and new markdown tokens (including code blocks) are appended to the active streaming reply, ensure auto-scrolling continues to follow the bottom of the content so new code blocks and diagrams become immediately visible as the assistant mentions them.

---

### 3.5 Settings Interface

In `web/src/features/settings/SpeechSettings.tsx`:
- Inside `<fieldset className="speech-live">`, add a selection field:
  - **Live Voice Response Mode**:
    - `Rich (Default)`: "Streams full replies with code on screen; reads spoken explanations aloud."
    - `Conversational`: "Short, audio-first replies without code or lists."

---

### Consolidation acceptance checks

Hold a synthetic reply stream while audio is playing; acknowledge stop before emitting its terminal event and assert no replacement is sent early. Confirm the replacement is spoken and returns to listening. Also cover stop refusal, End during stop confirmation, definitive refusal, explicit ambiguous retry with its original request/spoken/rehearsal identity, IME Enter, separate drafts on timeout/remount, and streaming tilde/long-backtick fences with shorter embedded fences. No real microphone or paid provider is required.

## 4. Verification & Testing Strategy

1. **Backend Tests:**
   - Migration test verifying schema 1300 applies cleanly and defaults `live_mode` to `'rich'`.
   - Settings test verifying `PUT /settings/voice` updates and validates `live_mode`.
   - Prompt assembly test verifying `spoken_rich` is selected by default for spoken turns.
   - Speech sanitizer test verifying `speakable()` strips code blocks without `"code shown on screen"`.

2. **Web Tests:**
   - `speechText.test.ts`: verify code blocks produce empty text while inline code is retained.
   - `speakAsWritten.test.ts`: verify `nextPiece` smoothly skips closed code blocks and continues to following sentences without emitting dummy text.
   - `LiveVoice.test.tsx`: verify `sendText` sends turn with `spoken: true`, switches to thinking/speaking, and handles replies.
   - `SpeechSettings.test.tsx`: verify `live_mode` changes are persisted and rendered in the settings view.

3. **End-to-End Walkthrough:**
   - Start live voice mode.
   - Type or paste a programming prompt ("Show me a Python binary search implementation").
   - Confirm response stream renders Python code with syntax highlighting on screen.
   - Confirm TTS speaks the explanation without reading code or saying "Code shown on screen".
   - Confirm mic remains active and conversational loop continues after playback completes.

