# Models: configuration and API

The assistant can run on Anthropic, OpenAI, Oxyy, a custom model gateway, local Ollama models,
and the free tiers of Google AI Studio, Groq and OpenRouter. Only the primary chat model
changes at runtime, from the app; every other stage is set in `.env`
([setup.md](setup.md), step 5).

Code: `src/assistant/agent/catalog.py` (the list, availability, prices),
`agent/providers/__init__.py` (which model serves each tier), `agent/providers/openai_tools.py`
(the adapter for every OpenAI-compatible provider), `agent/providers/ollama.py` (the adapter for
local Ollama models, on Ollama's own chat API), `agent/model_routes.py` (the API),
`usage/costs.py` (the cost report).

## How a stage finds its model

| Tier | Resolution |
| --- | --- |
| conversation | Your pick in the app, else `ASSISTANT_PRIMARY_MODEL`, else the first available free model. If that model can't be reached right now, `ASSISTANT_FALLBACK_MODEL` answers instead and the turn shows a note saying so. |
| background | `ASSISTANT_BACKGROUND_MODEL`, else the primary default from `.env` |
| light | `ASSISTANT_LIGHT_MODEL`, else the background model. Background preparation: recall cards, summaries, memory. Local Ollama by default in the example `.env`. |
| grading | `ASSISTANT_GRADING_MODEL`, else the background model. Marking an answer in a drill or mock interview, where speed and cost matter. |
| a single policy | `ASSISTANT_POLICY_MODELS` entry for it, else its tier |

Chat roles always use the conversation tier. A model is pinned for each call, so the budget
quote, the call and its trace all name the same model.

## Local models and the context window

Local models are called through Ollama's own `/api/chat`, not its OpenAI-compatible `/v1`
endpoint. `/v1` cannot set the context size, so Ollama cut every prompt to its default window
(about 2,000 tokens) and the rules and tools at the start of a long prompt never reached the
model. The native adapter sets, per call:

- `num_ctx`: `ASSISTANT_OLLAMA_NUM_CTX` (default 8192), grown in 1,024-token steps when a
  request needs more, up to `ASSISTANT_OLLAMA_MAX_CTX` (default 16384). It never shrinks
  while the app runs, because a changed window makes Ollama reload the model. A bigger window
  uses more memory. If a request needs more than the ceiling, the log says so.
- `keep_alive`: `ASSISTANT_OLLAMA_KEEP_ALIVE` (default `30m`), so the model stays loaded
  between turns.
- `think`: off for hybrid Qwen3 models unless the call asks for medium or high effort.
- `format`: a structured call sends its JSON schema, so the output is constrained to it.

## Rules that keep costs safe

- Free models (local and free tiers) cost $0 and need no spending limit.
- Premium models need a session and daily limit, and a price. A premium model with no price
  is refused in live mode with `unpriced`.
- Fallback happens before a call is sent, so the fallback model is budgeted like any other.
- Web search with the model's own tool is Claude only. Other models use the app's own
  search (SearXNG, Tavily, then Brave, whichever are set up), and no search otherwise.

## Custom model gateway

Use `provider: "gateway"` for an endpoint that supports OpenAI-compatible Chat Completions.
Codeify model entries can use `provider: "codeify"` and share the same settings.
Set both `ASSISTANT_GATEWAY_URL` to its API base URL and `ASSISTANT_GATEWAY_API_KEY` to the
key from that same service. The app uses the full model identifier supplied by the gateway.
`ASSISTANT_BASE_URL` is an alias for `ASSISTANT_GATEWAY_URL`. If both are present, use
`ASSISTANT_GATEWAY_URL` as the explicit override. Set the gateway key in `ASSISTANT_GATEWAY_API_KEY`.

```dotenv
ASSISTANT_GATEWAY_URL=https://your-gateway.example/v1
ASSISTANT_GATEWAY_API_KEY=your-gateway-api-key
ASSISTANT_MODELS=[{"id":"gateway-haiku","label":"Claude Haiku 5.5 (gateway)","provider":"gateway","model":"claude-haiku-5-5","tier":"premium","price":{"input":0.10,"output":0.50,"cached_input":0.01}}]
```

Use your gateway's prices per million tokens. Check its support for streaming and any tools
or structured outputs you use. The example assumes it accepts `claude-haiku-5-5` as the API
model ID. Oxyy can run alongside a custom gateway using its own key and endpoint.

If you copied the earlier shortlist that paired `ASSISTANT_GATEWAY_*` with `provider: "oxyy"`,
change those entries to `provider: "gateway"`. Keep their `id` values so existing model selections
still resolve. Usage for new calls is recorded as `gateway:<model>`.

## Oxyy

Oxyy is an optional provider alongside the direct providers. Adding its key does not
reroute existing models. Its [API](https://oxyy.ai/docs) uses OpenAI-compatible Chat
Completions at `https://api.oxyy.ai/v1`; the assistant reuses its existing adapter for
streaming, function tools and structured JSON.

1. Set `OXYY_API_KEY` (or `ASSISTANT_OXYY_API_KEY`) in `.env`. Use `ASSISTANT_OXYY_URL`
   if you need to override Oxyy's default base URL. Keep the key on the backend.
2. Add metered models to `ASSISTANT_MODELS`, with `provider: "oxyy"`,
   `tier: "premium"` and their Oxyy token prices (see below for genuinely free models).
   Merge entries into an existing array;
   replacing it would discard your other overrides. This example uses GPT-5.5's standard
   input/output rates from [Oxyy's model page](https://oxyy.ai/models/gpt-5.5), checked on
   2 November 2026. Its current promotional rates are lower; the example estimates
   conservatively. Verify your current model, access and prices first:

   ```dotenv
   OXYY_API_KEY=your-key
   ASSISTANT_MODELS=[{"id":"oxyy-chat","label":"GPT-5.5 via Oxyy","tier":"premium","provider":"oxyy","model":"gpt-5.5","price":{"input":5,"output":30}}]
   ```

   Prices are USD per million tokens. Optional `cached_input` sets a separate cache-read
   rate; when omitted, cached input is estimated at the full input rate. Set `tools` or
   `schema` to `false` for models without those capabilities. There is no automatic
   model discovery or price refresh: only entries you add appear in the model picker.
   Use rates that cover any long-context or cache-write surcharges for your model; this
   catalog has one configured rate per token kind rather than context-based price bands.
   Changing an entry's provider to `oxyy`, or changing an existing Oxyy entry's model,
   clears its inherited price and free-tier status; supply fresh Oxyy prices explicitly.
3. Restart the backend and select **GPT-5.5 via Oxyy** in the existing model picker.
   Alternatively set `ASSISTANT_PRIMARY_MODEL=oxyy-chat` as the default. A saved picker
   choice takes precedence over this default. Live mode and both spending limits are
   still required; no price means paid dispatch is refused.

Each stage remains independent: `ASSISTANT_BACKGROUND_MODEL=oxyy-chat` opts background
jobs in, and `ASSISTANT_LIGHT_MODEL` or `ASSISTANT_POLICY_MODELS` can opt other work in.
Leave their existing values to keep using direct or local models there. An unset
background stage inherits the configured primary default; an unset light stage inherits
background.

**Switch back:** select your previous direct/local chat model in the picker. If you
changed stage/default/policy values in `.env`, restore those and restart. Resetting the
saved chat choice with `PUT /api/v1/settings/model` and `{"primary": null}` restores the
`.env` default. Clear or replace a saved Oxyy choice before removing its entries/key.
Once no stage or saved choice uses Oxyy, its key and catalog entries can be removed.
The existing fallback only handles availability known before dispatch; an Oxyy error or
partial stream does not automatically send another paid request to a direct provider.

Usage records distinguish `oxyy:<model>` from the same model used directly. Spending
estimates and budget reservations use the configured Oxyy token rates; the gateway's
reported [`usage.cost`](https://oxyy.ai/docs/usage-and-cost) invoice field is not used for
reconciliation. Keep rates current. Missing usage retains the existing conservative
hold behavior. This integration uses application function tools and external search;
it does not enable Anthropic-native server tools or batch discounts through Oxyy.
Voice and embeddings retain their existing configuration.

### Free Oxyy models

Free starting credits and zero-priced models are different. Metered models funded by
starter credits keep `tier: "premium"` and their normal prices, so the app can account
for the credits consumed. Oxyy's [free GLM models](https://oxyy.ai/blog/glm-api-pricing-z-ai-guide)
include `glm-4.5-flash`, `glm-4.7-flash` and `glm-4.6v-flash` when checked on
2 November 2026. Verify current prices and access for your account before selecting one.

For a genuinely zero-priced model, add an entry with `tier: "free"` and explicit zero
input/output rates. `cached_input` must also be zero if supplied. For example:

```dotenv
ASSISTANT_PROVIDER_MODE=live
OXYY_API_KEY=your-key
ASSISTANT_MODELS=[{"id":"oxyy-free","label":"GLM-4.7-Flash via Oxyy","provider":"oxyy","model":"glm-4.7-flash","tier":"free","schema":false,"price":{"input":0,"output":0}}]
ASSISTANT_PRIMARY_MODEL=oxyy-free
```

Merge this entry into any existing `ASSISTANT_MODELS` array, restart, and select it in
the model picker if you already have a saved choice. This free model needs no session or
daily spending budget; other paid stages still do. Usage retains token counts at zero
cost. `schema: false` starts structured requests in JSON-object mode; function tools are
enabled by default and can be disabled with `tools: false` if needed for your model.
Free entries with absent/nonzero prices are rejected. Prices are trusted owner settings;
the app does not verify live pricing or account entitlements. Update the entry if the
provider changes its pricing. Zero prices are not appropriate for a paid model using
promotional credits.

The [Chat Completions API](https://oxyy.ai/docs/chat-completions) still requires `model`;
there is no documented automatic free-pool selector. The app sends the selected model ID.
Oxyy's [model API](https://oxyy.ai/docs/models) reports `accessible` and `access_reason`
for your key. Its [rate limits](https://oxyy.ai/docs/rate-limits) vary by tier/key and model;
the public guide does not establish a universal five-request limit or fixed pool size.
A `429` is reported as `rate_limited`, without switching to a paid model. App function
tools can make multiple model calls per turn, so a request limit may be reached before
the same number of chat messages.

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
    "grading": {"id": "claude-haiku", "...": "..."},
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

## Turn traces and replay

Every model call in a chat turn stores its exact request (system blocks, messages, tools) and
its reply, with time to first word and total time, in `turn_traces`. They are kept for 30
days, compressed (a few KB a call), removed with the turn, and not exported.

```
python -m assistant replay                    # recent turns that have traces
python -m assistant replay TURN_ID            # send the stored call again to the same model
python -m assistant replay TURN_ID --model ollama:qwen3:8b --round 1
python -m assistant replay TURN_ID --stable-file new-prompt.md
```

A replay prints the stored reply next to the new one and changes nothing in the database. A
paid model needs `--allow-paid`, because a replay is not counted against the budget. This is
how a turn that went wrong becomes a test, and how a model is compared on your own
conversations.

## Checking a model

```
python -m assistant models check                      # the models your .env uses
python -m assistant models check --model ollama:qwen3:8b --max-context 16000
python -m assistant models check --model gpt-5-nano --allow-paid
```

For each model it measures, instead of assuming: how much of a long prompt it still uses (a
secret code is placed at the very start and asked for back, at 1,500, 4,000 and 8,000 tokens;
a local model whose context window is too small fails the first size), whether it returns JSON
that matches a schema, whether it calls a tool with valid arguments, and its time to first
word and words per second. Results are printed and saved to `model-profiles.json` in the data
folder. A local model takes a few minutes at the largest size. Paid models are skipped unless
you pass `--allow-paid`, and are only tried up to 4,000 tokens, since each size is a paid call.
