# Setup

Everything the app needs from you, in the order to do it. Steps 1 to 3 give a working app in
demo mode with no keys; each later step turns on one more thing and can be done any time.

The app runs on your Mac, bound to `127.0.0.1`. Nothing is reachable from other devices
until you set up the phone (step 8), and no passphrase is needed while it stays on loopback.

| Step | What it turns on | Needs |
| --- | --- | --- |
| 1. Install and run | The app in demo mode | uv, Node |
| 2. `.env` | Your settings | Nothing |
| 3. Passphrase | Sign-in for the phone and other devices | Nothing |
| 4. Local models (Ollama) | Free, private replies on the Mac | About 6 GB of disk |
| 5. Model keys | Claude, OpenAI and free cloud models | Accounts and keys |
| 6. Go live | Real replies, within spending limits | Step 4 or 5 |
| 7. Google | Calendar reminders and Gmail suggestions | A Google Cloud project |
| 8. Phone | The app on Android and iPhone | Tailscale |
| 9. Optional extras | Free web search, source folders, capture extension or bookmarklet | See each |
| 10. Voice | Read replies aloud, talk instead of typing, live voice | About 2 GB of disk |

## 1. Install and run

```sh
brew install uv node        # once, if you don't have them
uv sync
npm --prefix web ci && npm --prefix web run build   # the web app, served at / once built
uv run python -m assistant run                       # API and worker on http://127.0.0.1:8000
```

Open http://127.0.0.1:8000. In demo mode replies are scripted and free, so you can click
through everything before adding any keys.

**Start it with the Mac.** Once it works, let macOS run it instead of a Terminal window:

```sh
uv run python -m assistant autostart install            # add --speech for the voice server
uv run python -m assistant autostart status             # running (pid …), or why not
```

It then starts at login and again ten seconds after a crash; `autostart stop` stops it until
the next login (`start` brings it back), and `autostart remove` undoes it. Logs are in
`data/logs/assistant.log`. After changing `.env` or pulling new code, run
`autostart stop` then `autostart start`. A `restore` stops and restarts it by itself. Don't
also run `python -m assistant run` in a Terminal while it's on: both want port 8000.

The assistant makes a backup by itself every night after 3am, keeping 14; Settings > Backups
shows the last one. To keep copies off the Mac, see
[backups](backup-restore.md#nightly-backups).

## 2. Settings in `.env`

```sh
cp .env.example .env
```

[`.env.example`](../../.env.example) explains every setting. Restart the app after you change
`.env`; variables already set in your terminal win over it. A line like `KEY=` means "not set".

## 3. Owner passphrase

```sh
uv run python -m assistant init
```

The phone and any non-loopback address always ask for it. Choose a long one.

## 4. Local models with Ollama (recommended)

Ollama runs open models on the Mac for free, and nothing leaves the machine. On a 16 GB
M-series Mac, Qwen3 8B (about 5 GB) runs well next to the app; Qwen3 4B is the lighter option.

1. Install it from https://ollama.com/download, or `brew install ollama`. The app version
   starts at login on its own. With Homebrew, use `brew services start ollama`.
2. Pull the models:

   ```sh
   ollama pull qwen3:8b
   ollama pull qwen3:4b     # optional, faster for small jobs
   ollama pull nomic-embed-text   # search by meaning (about 270 MB)
   ```

3. Check that the assistant sees them: `GET /api/v1/models` shows `"available": true` for
   `ollama-qwen3-8b`. If not, `unavailable_reason` says why (not running, or not pulled).

Good to know:

- Search by meaning: with `nomic-embed-text` pulled, the worker gives every note, source
  section and chat message a vector in the background (`GET /api/v1/search/meaning` shows
  how many are done). Search and "what did we say about..." then find things that share no
  words with the question. Set `ASSISTANT_EMBEDDINGS_MODEL=off` to turn it off; without the
  model, or with Ollama stopped, search is keyword search as before. Memories, session
  summaries and each exchange (your message with the reply) get vectors too.
- Trying a better embedding model or a reranker (memory research D6). Both are optional and
  stay only if the harder test set says they help:

  ```sh
  ollama pull qwen3-embedding:0.6b          # about 640 MB
  # a reranker: any local server with the /rerank API, e.g. llama.cpp
  llama-server -m Qwen3-Reranker-0.6B-Q8_0.gguf --reranking --port 8012
  uv run python -m evals.retrieval --compare \
    "nomic:ASSISTANT_EMBEDDINGS_MODEL=nomic-embed-text" \
    "qwen:ASSISTANT_EMBEDDINGS_MODEL=qwen3-embedding:0.6b" \
    "qwen+rerank:ASSISTANT_EMBEDDINGS_MODEL=qwen3-embedding:0.6b,ASSISTANT_RERANKER_URL=http://127.0.0.1:8012"
  ```

  Keep the column that wins: set `ASSISTANT_EMBEDDINGS_MODEL` (and `ASSISTANT_RERANKER_URL`)
  in `.env`. Changing the embedding model re-embeds everything in the background, a few
  minutes for a few thousand sections. The reranker gets 0.3 seconds per search and is
  skipped for a minute when it doesn't answer, so a stopped server never slows search.
- Memory checks: `uv run python -m evals.memory` plays seven multi-day stories (a preference
  that must persist, a Me fact that must stay in Me, a fact that must expire...) and says
  which pass. It calls no model.
- The first reply after a while is slower, since Ollama loads the model into memory.
- Long conversations need a bigger context than Ollama's default. If replies seem to forget
  the start of a thread, start Ollama with a larger one, for example
  `OLLAMA_CONTEXT_LENGTH=16384 ollama serve`.
- Qwen3 thinks before it answers. The app hides that thinking, but it takes time; a model
  without it (for example `ollama:llama3.1:8b`) is quicker for light calls.
- Not every local model handles tools. Qwen3 and Llama 3.1 or later do. A model added with
  `"tools": false` still chats, just without notes, reminders or other tools.
- Another Ollama server is fine: set `ASSISTANT_OLLAMA_URL`.

## 5. Model keys

Add the keys you have to `.env`. Each model appears as available once its key is set.

| Provider | Key | Where | Cost in the app |
| --- | --- | --- | --- |
| Anthropic | `ANTHROPIC_API_KEY` | https://platform.claude.com/settings/keys | List price, counted against your limits |
| OpenAI | `OPENAI_API_KEY` | https://platform.openai.com/api-keys | List price, counted against your limits |
| Optional model gateway | `ASSISTANT_GATEWAY_API_KEY` | Your gateway dashboard | Configured token prices; explicitly zero-priced free models need no budget |
| Oxyy | `OXYY_API_KEY` | https://oxyy.ai/docs | Configured token prices |
| Google AI Studio | `GEMINI_API_KEY` | https://aistudio.google.com/apikey | $0 (free tier, rate limited) |
| Groq | `GROQ_API_KEY` | https://console.groq.com/keys | $0 (free tier, rate limited) |
| OpenRouter | `OPENROUTER_API_KEY` | https://openrouter.ai/settings/keys | $0 for `:free` models |

Free cloud tiers may use your prompts to improve their models. Keep personal work on Ollama
or a paid key.

Set `ASSISTANT_GATEWAY_URL` to the Chat Completions base URL that matches your gateway key.
Add the models and their prices to `ASSISTANT_MODELS`, then select one in the model picker.
[Custom gateway setup](models.md#custom-model-gateway) has a complete example.
[Oxyy setup](models.md#oxyy) uses its own credentials and model entries.
Genuinely zero-priced Oxyy models can use `tier: "free"` with explicit zero prices;
free starter credits for a metered model still use `tier: "premium"`.

### Which model does what

| Setting | Used for | Recommended |
| --- | --- | --- |
| Primary (picked in the app; default `ASSISTANT_PRIMARY_MODEL`) | Chat with every role, study guides, note reviews, interview feedback | `claude-sonnet`, or `claude-haiku` to spend less |
| `ASSISTANT_BACKGROUND_MODEL` | Preparation, exercises, imports | `claude-haiku` (Batches halve the price) |
| `ASSISTANT_LIGHT_MODEL` | Bookmarks, recall questions, misconception checks | `ollama-qwen3-8b` |
| `ASSISTANT_FALLBACK_MODEL` | Answers when the primary can't be reached right now | `claude-haiku` |
| `ASSISTANT_POLICY_MODELS` | One policy on its own model | Only when a policy needs it |

Prices for Claude and OpenAI models are built in and dated. To add a model or correct a
price, use `ASSISTANT_MODELS` (see `.env.example`). A premium model with no price is
refused in live mode, so the daily limit always holds. [models.md](models.md) has the API
for the model picker and the cost report.

## 6. Go live, with a spending limit first

1. Set `ASSISTANT_PROVIDER_MODE=live` and restart.
2. In Settings, set a session limit and a daily limit (or `PATCH /api/v1/budgets` with
   `{"session_limit_usd": "0.50", "day_limit_usd": "2.00", "request_id": "..."}`). Paid calls
   are refused until both exist. Free and local models don't need them.
3. Send one message. `GET /api/v1/usage` shows today's spending, and
   `GET /api/v1/usage/costs` shows spending per day and model (`?format=csv` downloads it).

## 7. Google: Calendar reminders and Gmail

One OAuth client covers both. Do this once in [Google Cloud Console](https://console.cloud.google.com):

1. Create a project. Enable the **Google Calendar API** and, for mail, the **Gmail API**.
2. Set up the OAuth consent screen as **External**, in testing, and add your own Google
   account as a **test user**. Add the scopes `calendar.app.created` and, for mail,
   `gmail.readonly`.
3. Create an OAuth client of type **Web application** with these redirect URIs:
   - `http://127.0.0.1:8000/api/v1/calendar/callback`
   - `http://127.0.0.1:8000/api/v1/mail/callback`
4. Download the client JSON somewhere outside the data directory and set
   `ASSISTANT_GOOGLE_CLIENT_SECRETS_FILE=/path/to/client_secret.json`. If you run on another
   port, also set `ASSISTANT_GOOGLE_REDIRECT_URI` and `ASSISTANT_GOOGLE_MAIL_REDIRECT_URI`.
5. Restart, then in Settings choose **Connect calendar**, and for mail name a label and choose
   **Connect Gmail**. Connect from the Mac's browser, since Google sends you back to
   `127.0.0.1`.

While the consent screen is in testing mode, Google ends the sign-in after 7 days, and
Settings asks you to connect again.

### Calendar

Reminders are written as events in a calendar the app creates. The `calendar.app.created`
scope lets it see and change only that calendar. Your phone shows the events once that
calendar is visible in the Google Calendar app, whether or not the Mac is awake.

To revoke access, choose Disconnect in Settings (this removes the stored token), and remove
the app under "Third-party access" in your Google account if you want Google to forget the
grant too. The events already written stay in the app's calendar until you delete it.

### Gmail (one label, read-only)

The assistant turns bills, renewals, interviews and deadlines from your mail into suggested
to-dos. It reads only messages with the label you choose (default `Assistant`; a Gmail filter
can add it for you). Google cannot narrow `gmail.readonly` to one label, so the app does: it
lists only that label and drops any message without it unread.

The app checks the label every hour, or when you choose Check now. Each new message is read
once, and only what was found is kept: kind, title, date, amount, the line it came from, and a
link back to Gmail. The body is never stored. Suggestions are personal: the mentor sees
pending ones, the tutor and coach never do. The sign-in token is kept in
`secrets/google-gmail-token.json`, separate from the calendar's.

Disconnect in Settings revokes the token and deletes everything extracted. To-dos you already
added stay unless you untick "Keep to-dos I added from mail".

### Study Coach practice lists

Open **Add practice list** beside the Study Coach composer. Paste one problem name or
link per line, upload a CSV, TSV, PDF, Markdown or text file, or enter a public link.
For tables, a **Problem** column is enough. **URL**, **Difficulty**, and **Topic** give
the coach more context. Paste up to 200,000 characters or upload a file up to 2 MiB.
Lists added during setup follow the discussion into the new track. The chat can refer
to them, and the DSA planner uses them for that track's problem choices. Open a saved
list and use **Pick a problem** to draw one immediately.

### Study Coach email

Add `http://127.0.0.1:8000/api/v1/study-coach/email/callback` to the OAuth client's redirect
URIs and include `gmail.send` and `gmail.readonly` on the consent screen. On another port,
set `ASSISTANT_GOOGLE_STUDY_MAIL_REDIRECT_URI` to match. Connect Gmail from **Study Coach**.
Reconnect a previous send-only connection to grant reply access.

Gmail grants mailbox-wide read permission. Study Coach checks recent threads opened by
its own notes and reads a body only when Gmail shows a reply sent from your verified address
back to that address. Reply directly to a note, in your own words. The coach reads each reply
with the light model (what happened, why, and anything you want changed), and the next note
takes it into account. A clear instruction such as a new deadline, pace or pause is applied;
anything less certain is left for the coach to raise in its next note. While a reply is still
unread (for example, no model is available), the next scheduled note waits for it.

Each morning and evening the coach writes the note itself with your chat model: it decides
whether to carry an unfinished assignment forward, reframe it, try something new, or stop and
ask what is getting in the way. If the model can't write in time, a plain template note goes
out and re-sends the open assignment. In the app, tell the coach how it went in the
discussion. In Telegram, `/study done`, `/study partial`, `/study not today` or `/study stuck`
works, optionally followed by a few words about why.

The coach offers **Start coaching** when it thinks it has enough to begin; you can keep
talking, press it, or simply tell it to go ahead. Regular notes use
the saved reminder schedule, starting the next day if the morning time has already passed.
Discussion needs an available live chat model. If the model cannot reply, the composer
keeps your message so you can retry. Starting coaching opens the track with its setup
conversation still available to the coach.
At the top of **Discuss your plan**, choose **Email me a fresh note**. With Gmail connected,
the coach uses your chat model to write and send a note about your current discussion or
selected track. It can suggest a follow-up, optional extra practice or preparation for an
upcoming session. This works with scheduled reminders turned off.

The Mac must be awake and the app running to send notes or check replies. The worker
sends only the current daily note after waking. A delivery marked unknown stays blocked
from retry. Disconnect Gmail in Study Coach to revoke the separate grant.

## 8. Phone access through Tailscale

Tailscale is a private network of only your own devices. The app keeps listening on
`127.0.0.1`, and `tailscale serve` gives the Mac an HTTPS address only your devices can open.
You don't need your own TLS certificate, an open port or a router change: Tailscale provides
the certificate. Full details are in [phone.md](phone.md).

1. Do step 3 (passphrase) first.
2. Install Tailscale on the Mac and the phones, signed in to the same account.
3. In the Tailscale admin console, under DNS, turn on **MagicDNS** and then **HTTPS
   certificates**.
4. Find the Mac's name with `tailscale status` (it looks like `my-mac.tail1234.ts.net`), set
   `ASSISTANT_PHONE_HOST=my-mac.tail1234.ts.net` in `.env`, and restart the app.
5. Run `tailscale serve --bg 8000`. It keeps serving after restarts.
6. On the phone, open `https://my-mac.tail1234.ts.net` with Tailscale connected and sign in.
   Install it: Chrome's *Install app* on Android, Safari's Share then *Add to Home Screen* on
   iPhone. Turn on notifications from Settings inside the installed app.

The phone works only while the Mac is awake and the app is running. If the phone ever shows
the app without asking for the passphrase, stop serving with `tailscale serve --https=443 off`.

## 9. Optional extras

### Web search

Claude models search with Anthropic's own tool. Otherwise the app's own search tries the
engines you set up, cheapest first, and moves on when one fails. You need at least one.

**SearXNG (free, recommended).** An open-source search server on your Mac that asks Google,
Bing, DuckDuckGo and others for you. There is no key and no cost, but results can be patchy
when those engines rate-limit it, which is why the paid engines below are useful as backup.

```bash
mkdir -p ~/searxng && cd ~/searxng
docker run -d --name searxng --restart unless-stopped -p 127.0.0.1:8888:8080 \
  -v "$PWD:/etc/searxng" searxng/searxng
```

This needs Docker Desktop (or OrbStack). The first start writes `~/searxng/settings.yml`:
open it, under `search:` set `formats: [html, json]`, and run `docker restart searxng`. Add
`ASSISTANT_SEARXNG_URL=http://127.0.0.1:8888` to `.env` and restart the app. To check it
works, open `http://127.0.0.1:8888/search?q=mutex&format=json`.

**Tavily.** 1,000 free searches a month with no card. Put the key in
`ASSISTANT_TAVILY_API_KEY` and enter a price of 0.00 in Settings > Web research while you stay
inside the free allowance.

**Brave.** $5 per 1,000 searches, with $5 of free credit a month (signing up needs a card).
Put the key in `ASSISTANT_BRAVE_API_KEY` and enter 5.00 in Settings > Web research.

A paid engine without a price is skipped, so a search is never treated as free by mistake.

### Source folders

Add a folder of notes in Settings, or with `POST /api/v1/source-folders`
(`path`, `kind` = `web_notes` or `plain`, optional `scan_interval_s` and `workspace_ids`).
The first scan starts at once and later scans run on the interval. If a folder is moved or
unmounted, the startup check logs a warning and the folder's sources stay as they were.

### Capture from the browser (bookmarklet)

In Settings > Capture from the browser, choose Set up this device. That browser gets its own
capture key (kept in the app's local storage, never in the bookmarklet), and the section shows
a "Save to assistant" link: drag it to the bookmarks bar. On a phone, copy it and paste it as a
bookmark's address; open the app over Tailscale first, so the bookmarklet points there.

On any page, click the bookmark. It opens the app's capture page with the page's address,
title and text (or only what you selected). The capture page shows exactly what will be saved;
choose the workspace and Save.

- The bookmarklet reads nothing but the address, title and text. The capture page sends the
  key as a bearer header and never sends cookies; a session cookie alone cannot capture.
- Pages that block pop-ups need pop-ups allowed once. Video players, embedded frames and
  protected readers are not captured.
- Revoke a device in the same section; its capture page then says capture was turned off.

### Capture from the browser (Chrome extension)

On the Mac, the extension is the better way: one click or a right-click on a selection, no
pop-up, and it works on sites that block bookmarklets. Load the `extension` folder in Chrome
(`chrome://extensions`, Developer mode, Load unpacked), then in Settings > Capture from the
browser choose Set up the Chrome extension and paste the key in the extension's options. See
`extension/README.md`. It works in Chrome, Edge, Brave and Arc; keep the bookmarklet for the
phone.

## 10. Voice: read aloud, push-to-talk and live voice

Voice runs on the Mac for free: Kokoro reads replies aloud and Whisper writes down what you
say. One local server does both, and the phone uses it through the app, so audio never leaves
your devices. Without it, the app can still read aloud with the browser's own (flatter) voice.

1. Install and start [mlx-audio](https://github.com/Blaizzy/mlx-audio), which runs both models
   on Apple Silicon:

   ```sh
   uv tool install --with "misaki[en]" \
     --with "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl" \
     "mlx-audio[server]"
   mlx_audio.server --host 127.0.0.1 --port 8880
   ```

   The first request downloads the models (about 2 GB) from Hugging Face, so it is slow once.
   Kokoro's text processing needs Misaki's English dependencies and spaCy's small English
   model in the **speech tool's**
   environment. `uv add misaki` only installs it in this project's environment and does not
   repair an installed `mlx_audio.server`. If the tool is already installed, rerun the
   install command above, then restart the speech server.
2. In `.env`, set `ASSISTANT_SPEECH=local` and restart the app. The other `ASSISTANT_TTS_*`,
   `ASSISTANT_STT_*` and `ASSISTANT_SPEECH_URL` defaults match the command above.
3. Check: `GET /api/v1/voice` shows `"reachable": true` and the voices. Pick a voice, speed
   and whether replies are read automatically with `PUT /api/v1/settings/voice`.
   The MLX voice-list endpoint requires `?model=mlx-community/Kokoro-82M-bf16` (or your
   configured TTS model). Reachable confirms connectivity, not successful synthesis; try
   reading a short reply aloud to check the model and its text-processing dependencies.

Read-aloud only, with no speech-to-text: [Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI)
(`./start-gpu_mac.sh`, also on port 8880) works the same way; set
`ASSISTANT_TTS_MODEL=kokoro`. The phone's keyboard dictation then covers talking.

**Read-aloud playback.** With automatic reading enabled, new replies start speaking at a
complete sentence while the answer is still being written. Pause/Resume retains your place;
Stop ends reading, and Read aloud starts again. Speed changes apply to local audio immediately
without another synthesis request. The player prepares one clip ahead, with one synthesis
request at a time. The first sentence still needs synthesis, so a cold local model can take
longer to begin.

Completed local audio is reused in the same tab for ten idle minutes, subject to a 50 MiB
cache limit. Changing the text, voice or configured speech model prevents incompatible reuse.
Refreshing the page clears the cache; signing out clears it and stops playback. Replaying
browser speech uses the browser again, and browser speed changes apply from the next sentence.
Browser pause/resume support depends on the device. These browser limitations do not apply to
local audio playback.

**Live voice.** With the speech server running and voice enabled, a waveform button appears
next to the microphone in every chat: a hands-free conversation that listens, sends what you
say when you pause, speaks the reply as it is written, and listens again. Say "stop listening"
or press End; it also turns off after 35 seconds of quiet (90 in interviews). In an interview
it reads each question aloud, and "next question", "a hint", "pause" and "repeat the question"
work as spoken controls. Settings > Voice has the pause length, the quiet times, and whether
speaking over a reply interrupts it. On speakers, if replies stop by themselves, the
microphone is hearing them: use headphones, or turn interrupting off and tap Interrupt. On the
phone, live voice stops when the screen locks or the app goes to the background.

Hindi voices are `hf_alpha`, `hf_beta`, `hm_omega` and `hm_psi`. They haven't been tried with
mlx-audio yet; if Hindi sounds wrong, tell me which server and voice you used. The API is in
[models.md](models.md#voice).

## 11. Telegram: chat and reminders anywhere

A private Telegram bot gives you the Me conversation and your reminders on any phone, even
away from Tailscale. It's free, and the app reaches Telegram itself, so no public URL is needed.

1. In Telegram, open @BotFather, send `/newbot`, and pick a name and a username ending in `bot`.
   BotFather replies with a token like `123456789:AA...`.
2. Add it to `.env` and restart the app:

   ```sh
   ASSISTANT_TELEGRAM_BOT_TOKEN=123456789:AA...
   ```

3. Get a link code (valid ten minutes) and send it to your bot:

   ```sh
   uv run python -m assistant telegram-link
   ```

   It prints something like `/start ABCD2345`. Send exactly that to your bot; it answers
   "Linked." (Once Settings shows Telegram, a button there does the same.)

Good to know:

- Only the linked chat is answered; anyone else who finds the bot gets one line saying it is
  private. `/unlink` in the chat, or `POST /api/v1/telegram/unlink`, stops it.
- Messages go to the same Me conversation the app shows, so you can continue either side.
- Reminders arrive in the chat too, after quiet hours and the daily cap. Personal ones show no
  title, like the lock screen.
- Each morning, after the morning prompt, the chat gets today's plan; each evening it gets the
  evening summary with the assistant's note. Once a day each, never in quiet hours, and
  personal (Me) work is not listed. The worker sends these, so keep it running.
- On Sunday at the weekly check-in time (19:00 by default, in Settings > Reminders) it sends
  the week: this week's check-in, how many days you practised, each kind of practice counted,
  and last week's total beside it. No model is needed; with one, the check-in's note leads.
- Telegram's servers see these messages. Keep anything you'd rather not share with Telegram
  in the app.

## 12. DSA practice: LeetCode problems

Say "let's do LeetCode 485" in any study thread (or use the DSA page) and the app fetches the
problem once from LeetCode's public pages, keeps a copy, and works it with you as a tutor, an
interviewer, or a pen-and-paper round. No account or key is needed, and no cookies are sent.

1. Check that the Mac can reach LeetCode (this touches nothing in the database):

   ```sh
   uv run python -m assistant leetcode-check 485
   ```

   It prints the title, difficulty and the complexity budget read from the constraints, or
   why it failed (unreachable, blocked, premium, not found).
2. If LeetCode blocks it, practice still works: capture the problem page with the Chrome
   extension, paste the statement, or let the assistant use its memory of the problem once you
   confirm the title. To stop fetching altogether, set `ASSISTANT_LEETCODE=off`.
3. `ASSISTANT_LEETCODE_DAILY_LIMIT` (default 30) caps fetches a day; after a block the app
   waits an hour before trying again.

## 13. Your editor: the IDE link

The tutor and interviewer can read one practice folder while you work in it, check a step or a
class, and offer a nudge when you seem stuck. They read; they never change your files.

1. VS Code or Cursor: build and install the extension (details in `ide-extension/README.md`):

   ```sh
   python3 ide-extension/scripts/package_vsix.py
   ```

   Then Command Palette > **Extensions: Install from VSIX...** and pick
   `ide-extension/assistant-ide-link-1.0.0.vsix`.
2. In the assistant, Settings > Editors > **Pair an editor** shows a one-time code. In the
   editor run **Assistant: Pair with the assistant** and type it.
3. Open a practice folder and run **Assistant: Link this folder**; pick the workshop, DSA
   session, interview or study chat.
4. Zed, IntelliJ and others: link a watched folder from the app instead (`POST
   /api/v1/ide/watch` with the folder's full path, or the Editors screen once it's built). The
   worker reads saved files every few seconds.

Nudge timing and extra exclusions are in Settings > Editors (`GET/PUT /api/v1/ide/settings`).
For practice, turn off Copilot or Cursor Tab completions in the linked folder.

## 14. Project tasks: practice codebases

Nothing to install. The assistant hands you a copy of a practice project with one module's
code taken out (Bazaar, a Spring Boot shop; CityPass, plain Java design rounds) and reviews
each step by reading the module's files, the way an interviewer reads a design: stubs are
fine, and nothing has to compile or run.

1. Java 21 (`brew install openjdk@21`) only if you want to compile anyway: each folder has a
   Gradle wrapper, so `./gradlew compileJava` is all it takes. Some starters won't compile
   until you write the missing class (TASK.md says which).
2. Starter folders go in `~/practice` by default. To use another place, set
   `ASSISTANT_PRACTICE_DIR=/Users/you/somewhere` in `.env`.
3. The folder is watched by the worker (keep `python -m assistant run` going), so the editor
   extension is optional. With VS Code or Cursor you can still open the folder and link it to
   the task's workshop for the side panel.
4. After changing the originals under `practice/*/code`, run
   `uv run python -m assistant practice-check`. It lists tasks that no longer fit; read them,
   then `practice-stamp` records the new version.
5. Ask in chat for a module done another way ("payments with an adapter per provider") and
   the assistant writes a new task for it from the codebase map, in about a minute, for a few
   cents on the primary model. It then shows up beside the 45 as "written for you".

## Is it working?

- `GET /api/v1/maintenance/health` repeats the startup checks: database integrity, SQLite FTS5
  support, files the database references but cannot find, missing source folders, and a
  missing Google client file. The checks only report; they never repair or reset anything.
- `GET /api/v1/models` lists each model and whether it can be used now.
- `GET /api/v1/settings/model` shows the primary chat model, what is serving right now, and
  the other stages.
- In live mode, one chat message should show a cost in `GET /api/v1/usage/costs`, or $0 for a
  local model.
- On the phone, Settings > Phone notifications > *Send a test*.


## Optional companion learning and coaching

The companion implementation on `codex/companion-evolution` adds optional practice inside a conversation, exact-version note marks/skim, structured drawings and three authored missions, memory basis explanations, small habit experiments and fictional communication rehearsal. See the [delivery evidence](../release/2026-10-31-companion-delivery-evidence.md) for verification and remaining acceptance checks.

After deliberately choosing to try it, set the desired flags in your own `.env` and restart the backend:

```sh
ASSISTANT_COMPANION_LEARNING_ENABLED=true
ASSISTANT_COMPANION_VISUAL_ENABLED=true
ASSISTANT_COMPANION_PERSONAL_ENABLED=true
```

Each flag defaults false. Visual requires learning; personal coaching can be enabled independently. Turning a flag off hides its controls and disables its new routes/tools while retaining saved work. Memory correction/privacy repairs apply in either state. The flags do not authorize provider charges or change your model settings or spending caps.

In a study conversation, open **Practice & learning help**. Starters, saved drawing steps and fictional mission choices work without AI generation. Topic-based generation/review uses the configured worker and budgets, with self-review when no checked feedback is available. Ordinary tutor help may make an answer's independence uncertain; that is reflected conservatively in evidence.

In Library, open a note version and its companion panel for exact-version marks and skim. In Me, use **Small habit experiments** or **Practice a conversation**. A habit is a proposal until accepted; reminders are an additional explicit choice. Rehearsal uses Talk's normal composer, labels the simulation, and offers immediate finish/end plus a separate optional AI-feedback request. Rehearsal dialogue does not become an ordinary personal memory or real-world commitment.

### Study Notebook

Notebook is available under Learning. Ordinary writing, formatting, history and HTML/
print export need no model. Writing assistance uses the existing model settings and
spending limits after an explicit scope/cost review. Check against source needs attached
readable material; a bare link is a reference only. Direct PDF generation requires the
existing local Chromium printer; otherwise open the printable page and use Print → Save
as PDF. New notebook tables and canonical blobs participate in ordinary backups/exports.
