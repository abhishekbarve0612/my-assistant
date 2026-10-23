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
- Web search with the model's own tool is Claude only. Other models use Brave when it is
  configured, and no search otherwise.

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
