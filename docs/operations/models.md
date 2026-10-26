# Models: configuration and API

The assistant can run on Anthropic, OpenAI, local Ollama models, and the free tiers of
Google AI Studio, Groq and OpenRouter. Only the primary chat model changes at runtime, from
the app; every other stage is set in `.env` ([setup.md](setup.md), step 5).

Code: `src/assistant/agent/catalog.py` (the list, availability, prices),
`agent/providers/__init__.py` (which model serves each tier), `agent/providers/openai_tools.py`
(the adapter for every OpenAI-compatible provider), `agent/model_routes.py` (the API),
`usage/costs.py` (the cost report).

## How a stage finds its model

| Tier | Resolution |
| --- | --- |
| conversation | Your pick in the app, else `ASSISTANT_PRIMARY_MODEL`, else the first available free model. If that model can't be reached right now, `ASSISTANT_FALLBACK_MODEL` answers instead and the turn shows a note saying so. |
| background | `ASSISTANT_BACKGROUND_MODEL`, else the primary default from `.env` |
| light | `ASSISTANT_LIGHT_MODEL`, else the background model |
| a single policy | `ASSISTANT_POLICY_MODELS` entry for it, else its tier |

Chat roles always use the conversation tier. A model is pinned for each call, so the budget
quote, the call and its trace all name the same model.

## Rules that keep costs safe

- Free models (local and free tiers) cost $0 and need no spending limit.
- Premium models need a session and daily limit, and a price. A premium model with no price
  is refused in live mode with `unpriced`.
- Fallback happens before a call is sent, so the fallback model is budgeted like any other.
- Web search with the model's own tool is Claude only. Other models use the app's own
  search (SearXNG, Tavily, then Brave, whichever are set up), and no search otherwise.

## API for the model picker

All routes need a signed-in owner (or loopback). Mutations need the usual
`X-Assistant-Request: 1` header.

### `GET /api/v1/models`

Every model, free and local first.

```json
{
  "mode": "live",
  "models": [
    {
      "id": "ollama-qwen3-8b",
      "label": "Qwen3 8B (local)",
      "tier": "free",
      "provider": "ollama",
      "provider_name": "Ollama (local)",
      "local": true,
      "tools": true,
      "available": false,
      "unavailable_reason": "Ollama doesn't have qwen3:8b: run `ollama pull qwen3:8b`.",
      "price": {"input_usd_per_mtok": "0", "output_usd_per_mtok": "0"}
    }
  ]
}
```

`price` is `null` for a premium model with no known price. `tools: false` means the model
chats without tools; show that in the picker.

### `GET /api/v1/settings/model`

```json
{
  "mode": "live",
  "primary": {
    "chosen": "claude-haiku",
    "default": "claude-sonnet",
    "model": {"id": "claude-haiku", "label": "Claude Haiku", "available": true, "...": "..."},
    "serving": "claude-haiku-5-5",
    "fallback": {"id": "claude-haiku", "...": "..."}
  },
  "stages": {
    "background": {"id": "claude-haiku", "...": "..."},
    "light": {"id": "ollama-qwen3-8b", "...": "..."},
    "policies": {"recall": {"id": "ollama-qwen3-8b", "...": "..."}}
  }
}
```

`chosen` is your pick (`null`: the `.env` default applies). `serving` is the provider model
the next chat call will use after any fallback, in live mode only.

### `PUT /api/v1/settings/model`

Body `{"primary": "claude-sonnet"}` (a catalog id or a `provider:model` name), or
`{"primary": null}` to go back to the `.env` default. Returns the same shape as the `GET`.
Errors: `422 invalid` for an unknown model, `409 model_unavailable` when it can't be used
now (the message says why, for example a missing key).

### `GET /api/v1/usage/costs?days=30`

Spending from every model call, per local day, model and tier, newest first:
`total_usd`, `by_model` (`model`, `calls`, `cost_usd`) and `lines` (`day`, `model`, `tier`,
`calls`, `failed_calls`, token counts, `cost_usd`, `unpriced_calls`). Local and free models
show their tokens at `0.00`. `?format=csv` returns the same lines as a CSV download.

## Voice

Voice mode is free and local: a speech server on the Mac with OpenAI's audio API
(`ASSISTANT_SPEECH=local`, [setup.md](setup.md) step 10). Code: `src/assistant/voice/`.
Push-to-talk is: record in the browser, `POST /voice/transcribe`, put the text in the message
box (or send it), and `POST /voice/speak` with the reply when it completes.

Live voice mode (phase 2, `web/src/features/voice/`) is a hands-free loop in the web app over
the same two calls. It listens with the microphone, finds where you start and stop talking
(no model needed), sends a 16 kHz WAV clip to `/voice/transcribe` when you pause, and starts
the turn with `"spoken": true` (see below). It then speaks each finished sentence of the
reply with `/voice/speak` while the reply is still streaming, and goes back to listening.
While you talk it also transcribes the audio so far every couple of seconds, so your words
show as you speak. It needs the local speech server; it is not offered with the browser
fallback.

### `GET /api/v1/voice`

```json
{
  "server": {
    "configured": true,
    "reachable": true,
    "voices": [{"id": "af_heart", "label": "Heart (US English, female)"}],
    "fallback": null
  },
  "settings": {"enabled": false, "voice": null, "speed": 1.0, "auto_read": false, "language": null,
               "live_pause_ms": 1400, "live_idle_seconds": 35,
               "live_interview_idle_seconds": 90, "live_interrupt": true}
}
```

`fallback: "browser"` means there is no speech server (or it's stopped): use the browser's
`speechSynthesis` for read-aloud, and hide the microphone or use the keyboard's dictation.

### `PUT /api/v1/settings/voice`

Any of `enabled`, `voice` (a voice id; `null` uses `ASSISTANT_TTS_VOICE`), `speed` (0.5 to
2.0), `auto_read` (read each reply when it completes) and `language` (`"en"`, `"hi"`, or
`null` to detect). Live voice mode: `live_pause_ms` (600 to 5,000; the pause that ends your
turn; interviews use at least 2,200), `live_idle_seconds` (10 to 600; quiet while listening
that turns live voice off), `live_interview_idle_seconds` (10 to 900; the same in interviews)
and `live_interrupt` (speaking over a reply stops it). Fields left out keep their value; a
`null` clears only `voice` or `language`. Returns the settings.

### `POST /api/v1/voice/speak`

Body `{"text": "...", "voice"?: "hf_alpha", "speed"?: 1.1, "format"?: "mp3"}` (`mp3`, `wav`,
`opus` or `aac`). Returns the audio, streamed, ready for an `<audio>` element or
`new Audio(URL.createObjectURL(blob))`. Markdown, code blocks, links and citation marks are
taken out before reading; code is replaced by "code shown on screen". At most 6,000
characters after cleaning (`413 too_large`): read a long reply in parts.

### `POST /api/v1/voice/transcribe`

Multipart form: `audio` (the recording, for example `audio/webm` from `MediaRecorder` or
`audio/wav` from live voice, at most 25 MB), an optional `language`, and an optional `prompt`
(at most 600 characters of words the speech may contain, passed to servers that take a
vocabulary hint; mlx-audio's Whisper currently ignores it). Returns `{"text": "..."}`.

Errors for both: `409 voice_not_configured` (speech is off), `503 voice_unavailable` (the
server isn't running), `502 voice_failed` (the server refused). The first two carry
`details.fallback = "browser"`.

### Spoken turns

`POST /api/v1/threads/{id}/turns` takes `"spoken": true` for a message said in live voice
mode. The reply's request then carries a volatile system block asking for a reply written to
be heard (short, no lists or code, the message is a transcript); the interviewer gets its own
version (`agent/prompts/spoken.md`, `spoken_interviewer.md`). The flag is kept on the turn
(migration 1110, `turns.spoken`), and interview feedback is told which answers were spoken,
so transcription slips and filler aren't scored.
