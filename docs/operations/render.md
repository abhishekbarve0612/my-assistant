# Running the web version on Render

`render.yaml` at the repo root is a Render Blueprint: one web service that builds the web
app, then runs the API, the web app and the background worker together
(`uv run python -m assistant run`, on Render's `$PORT`).

## What works there and what doesn't

Render is a Linux server, not your Mac, so the parts that live on the Mac switch off by
themselves when `RENDER` is set (or `ASSISTANT_CLOUD=true`). The start log names each one:

| On the Mac | On Render |
| --- | --- |
| Local models (Ollama Qwen3) | Not available. Use API models: Gemini, Groq, OpenRouter (free tiers), Claude, OpenAI. |
| Search by meaning (Ollama embeddings) | Off; keyword search still works. |
| Voice: local Whisper + Kokoro | Off; read-aloud uses the browser's own voice. |
| Phone through Tailscale | Not needed: open the Render address on the phone and sign in. |
| SearXNG, local reranker | Off; use `TAVILY_API_KEY` (free monthly allowance) or Brave. |
| Mac launch agent, Mac app, watched folders, IDE folders | Mac only. |
| Backups to iCloud | Go to `<data dir>/backups` instead. |

A local address in a setting (`127.0.0.1`, `localhost`, a `.ts.net` name) is what gets
switched off. If you run Ollama or SearXNG somewhere reachable over the internet, put its
`https://` address in `ASSISTANT_OLLAMA_URL` / `ASSISTANT_SEARXNG_URL` and it is kept.

## Plan and data

`render.yaml` uses the **Starter** plan with a **1 GB disk** at `/var/data`
(`ASSISTANT_DATA_DIR`), about $7.25 a month. The database, stored files and nightly backups
live there and survive deploys, and the service stays awake so the worker keeps running
(reminders, Telegram, background jobs). Keep one instance: SQLite and the worker expect a
single process. With a disk, Render deploys by stopping the old instance first, so a deploy
has a short downtime.

The free plan has no disk: the database would be wiped on every deploy and restart, and the
service sleeps after 15 idle minutes, which pauses the worker.

## Setting it up

1. Render dashboard → New → Blueprint → pick this repository. Render reads `render.yaml`.
2. Fill in the values it asks for (all optional for a demo-mode try):
   - `ASSISTANT_PROVIDER_MODE=live` to use real models (leave empty for demo mode).
   - At least one key: `GEMINI_API_KEY` or `GROQ_API_KEY` (free tiers), `OPENROUTER_API_KEY`,
     `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`.
   - `ASSISTANT_PRIMARY_MODEL`, e.g. `gemini-flash-lite`, `groq-gpt-oss`, `claude-sonnet`.
     Without it the app picks the first free model that has a key.
   - `TAVILY_API_KEY` for web research, `ASSISTANT_TELEGRAM_BOT_TOKEN` for Telegram.
3. `ASSISTANT_OWNER_PASSPHRASE` is generated for you: copy it from the service's
   Environment tab. You sign in with it. Without it the app refuses to start.
4. After the first deploy, open the app, sign in, and set a daily spending limit in
   Settings: live mode only spends within a positive daily budget.
5. Google Calendar/Gmail: in your Google Cloud OAuth client add the redirect URIs
   `https://<your-service>.onrender.com/api/v1/calendar/callback` and `.../api/v1/mail/callback`
   (the app uses these automatically on Render), then set
   `ASSISTANT_GOOGLE_CLIENT_SECRETS_FILE` to a Render Secret File path
   (`/etc/secrets/<name>.json`).

If you created the service by hand instead of as a Blueprint, copy the build and start
commands from `render.yaml` and add the same environment variables in the dashboard.
Remove any Mac-only variables you pasted from your `.env` (they are ignored anyway), and do
not set `ASSISTANT_ALLOWED_HOSTS=*`.

## Checking a deploy

- The health check is `GET /api/v1/health` (`{"ok": true, ...}`).
- The start log lists `cloud host: switched off ...` for each Mac-only part it turned off.
- "No owner passphrase is set": add `ASSISTANT_OWNER_PASSPHRASE` (12+ characters) and redeploy.
