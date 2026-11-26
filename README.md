# Personal Assistant

An independent personal assistant for learning, coaching, deliberate practice, and a growing HTML study library, with a personal "Me" mentor. The working name is descriptive; branding is not decided.

**Current state (31 October 2026):** V1 to V4 are built, along with everything added since: model providers (Claude, OpenAI, Groq, Gemini, OpenRouter, local Ollama), push-to-talk voice through a local speech server, search by meaning, Telegram, scenario labs, sectioned study guides, the DSA practice partner, the daily debrief, the editor link (VS Code-family extension plus watched folders) and project practice codebases (Bazaar and CityPass). The web app covers all of these. The code lives at `github.com/abhishekbarve0612/my-assistant`.

Most of it has been checked with the fake model only. Live runs with real models, LeetCode and your own files are the next step; [setup](docs/operations/setup.md) lists everything to configure. Release notes are in `docs/release/`: [V1](docs/release/v1-evidence.md), [V2](docs/release/v2-evidence.md), [V3](docs/release/v3-evidence.md), [V4](docs/release/v4-evidence.md), then [agent quality](docs/release/agent-quality-evidence.md), [DSA](docs/release/dsa-evidence.md), [debrief](docs/release/debrief-evidence.md), [editor link](docs/release/ide-evidence.md) and [project practice](docs/release/practice-evidence.md).

## Run it

For the self-contained Apple Silicon Mac build, see [Mac app setup](docs/operations/mac-app.md).
It combines the existing interface with native Settings, menu bar services, managed local
speech, Keychain credentials, and opt-in task-linked focus sessions.

You need Python 3.12+ with [uv](https://docs.astral.sh/uv/), and Node 20.19+.

```sh
uv sync
npm --prefix web ci && npm --prefix web run build
uv run python -m assistant run        # http://127.0.0.1:8000: the app, its API and the background worker
```

It starts in **demo mode**: replies are free placeholders, and no model is called. To use real models, copy `.env.example` to `.env`, add a key or start Ollama, and set a session and daily spending limit in Settings:

```sh
ASSISTANT_PROVIDER_MODE=live
ASSISTANT_PRIMARY_MODEL=claude-sonnet     # chat; you can switch it in the app
ASSISTANT_BACKGROUND_MODEL=claude-haiku   # preparation, exercises, imports
ASSISTANT_LIGHT_MODEL=ollama-qwen3-8b     # bookmarks, recall items (free, local)
ANTHROPIC_API_KEY=...                     # or OPENAI_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, ...
```

Paid work is refused until both limits are set; free and local models need none. [Setup](docs/operations/setup.md) walks through everything in order: keys, Ollama, Google Calendar and Gmail, and the phone over Tailscale. [Models](docs/operations/models.md) covers model configuration and the API for the model picker. [Backup and restore](docs/operations/backup-restore.md) and [hosting](docs/operations/hosting.md) cover the rest of operations.

[Oxyy](docs/operations/models.md#oxyy) is an optional model gateway with its own key and
catalog entries. Select an Oxyy model per stage or keep your current direct/local models;
adding the gateway does not change the defaults.

For web development with hot reload, run `npm --prefix web run dev` (http://127.0.0.1:5173, proxied to the API).

## Write and review a DSA solution

Select **Practice a problem** in chat or open **Practice → DSA practice**. Enter a
LeetCode link or paste a statement and start a **Tutor** session. **Open code editor**
puts the editor beside the chat. Java and TypeScript suggestions and imported starter
code are available in the editor. For a custom statement, **Generate starter code**
asks the model for a method signature and fills in an empty wrapper.

**Submit code** records the exact draft in chat and asks the grading model to review it
within the existing spending limits. If a case likely fails, try your own input or reveal
a clue, the input, and the trace in stages. These results are predictions by inspection.
Full reviews cover the imported examples and up to three additional edge cases.
Use `ASSISTANT_GRADING_MODEL` to set the grading model or an
`ASSISTANT_POLICY_MODELS` entry for `dsa_code_review`, `dsa_code_guess`, or `dsa_starter`.

## Create an article in Notes

Open **Notes** in the Learning navigation. Choose a workspace, then add pasted material,
public URLs, supported files (including TXT/VTT/SRT transcripts), or existing sources.
You can also describe a topic and select **Include web research**. Review the suggested
approach, optionally answer its clarification questions, and generate a saved article.
Finished articles open in the ordinary Library reader.

Topic research uses the configured app search service (SearXNG, Tavily or Brave), reads at
most three public pages, and respects the existing spending rules. Provider-only search
does not supply this workflow's reusable source imports. Demo mode offers a basic outline
and source-extracted article; a live model is needed for tailored questions and rewritten
explanations. Unconfirmed requests and partial research imports remain recoverable.

## Review conversation feedback

Open **Settings → Conversation audit**, choose the conversations to review, and select
**Run audit**. Use a live background model; paid runs also require an explicit audit
allowance and the existing session/day spending limits. Later runs review new material
from saved progress. **Recheck selected history** deliberately scans older material again.

Results separate **Personal instructions** from **App improvements**, with conversation
evidence and qualified diagnoses. Completion or partial-result summaries appear in Inbox.
Copy a personal instruction into **Thread settings → How I explain things → Custom
explanation preference**, then confirm **Remember**. Copying alone changes no preference.
Unsupported destinations are labeled. App improvements can be accepted for planning,
dismissed, or marked resolved. Neither bucket automatically changes the assistant's prompts.

## Check it

```sh
uv run pytest -q
uv run ruff check src tests evals scripts
uv run python -m evals.v1.run --demo                     # scripted, free
npm --prefix web run typecheck
npm --prefix web test -- --run
npm --prefix web run build
uv run python scripts/backup-drill.py                    # disposable backup and restore
```

A live evaluation always needs an explicit cap: `uv run python -m evals.v1.run --live --budget-usd 0.50`. See [evals/v1/README.md](evals/v1/README.md).

## Layout

- `src/assistant/` is the backend: FastAPI, SQLite, and one background worker. Each feature is its own package (for example `library`, `sources`, `retrieval`, `coaching`, `reminders`, `calendar`, `mail`, `telegram`, `voice`, `interview`, `dsa`, `labs`, `debrief`, `ide`, `practice`, `agent`). `features.py` wires the hooks between them.
- `extension/` is the Chrome capture extension; `ide-extension/` is the editor link (build the `.vsix` with `python3 ide-extension/scripts/package_vsix.py`).
- `practice/` holds the Bazaar and CityPass reference codebases that project tasks are cut from.
- `web/` is the React and TypeScript client. `DESIGN.md` describes its design.
- `evals/v1/` holds scripted behaviour cases and their runner.
- `docs/` holds the specification, roadmap, plans, operations guides, release evidence, and the build handoffs (`docs/build/`) between the backend and the web app.

## Read in this order

1. [Product and architecture specification](docs/superpowers/specs/2026-10-22-personal-assistant-design.md): intended behaviour, V1 scope, architecture, data ownership, contracts, and acceptance criteria.
2. [Versioned roadmap](docs/roadmap.md): V1 through V5. V2 is interview practice and the phone companion.
3. [V1 implementation plan](docs/superpowers/plans/2026-10-22-v1-implementation.md): the 22 tasks. [docs/build/workstreams.md](docs/build/workstreams.md) shows how they were built in parallel.
4. [V1 release evidence](docs/release/v1-evidence.md): what was checked, how, and what is still open.

Revision 1 of the plan is kept in `docs/archive/2026-10-22-pre-review/`. The earlier [architecture proposal](docs/architecture/2026-10-22-assistant-proposal.md) and [capability brainstorm](docs/architecture/2026-10-22-capability-brainstorm.md) preserve the exploration that came before the plan.

The owner approved implementation of the [companion evolution package](docs/superpowers/specs/2026-10-29-learning-companion-evolution-design.md): varied practice with assistance evidence, bounded stuck help, exact-revision note overlays, structured teaching drawings, three authored missions, inspectable memory, habit experiments and simulated communication practice. The implementation is on `codex/companion-evolution`; [mechanical evidence](docs/release/2026-10-30-companion-mechanical-evidence.md) and the [whole-branch review](docs/review/2026-10-30-companion-whole-branch-review.md) record checks and required corrections. The [correction review](docs/review/2026-10-31-companion-correction-review.md) accepts the implementation fixes; [delivery evidence](docs/release/2026-10-31-companion-delivery-evidence.md) records passing regressions, browser samples and remaining acceptance gates.

New controls remain hidden by default. The separate opt-in settings are `ASSISTANT_COMPANION_LEARNING_ENABLED`, `ASSISTANT_COMPANION_VISUAL_ENABLED` and `ASSISTANT_COMPANION_PERSONAL_ENABLED` (set to `true` deliberately after acceptance). Visual practice also requires learning. Memory correction/privacy repairs apply regardless of those flags. Enabling a feature does not configure a model or authorize spending. Demo interaction and scripted tests establish mechanics; human teaching/coaching quality and live cost remain unmeasured.

## Source reuse

The Chatty foundation was copied by `scripts/import-foundation.py` from an explicit allowlist. `docs/architecture/source-manifest.json` lists every copied file and its hash. Learning Assistant and Web Notes served as behavioural references. Web Notes folders are read, never written. The source applications and their personal data stay separate.

## Study Notebook

Learning → **Notebook** (`/notebooks`) is the typing-first study surface: rich notes,
code, highlights, margin notes, sources and recoverable drafts. Its assistant actions
propose changes for review. Clean/Handwritten presentation and HTML/print export preserve
your words. The **Study** panel turns a saved page into recall questions or a separate
study guide built from the page and its attached sources. Existing **Notes** still generates study articles and **Write** composes
Letters. See [delivery evidence](docs/release/2026-11-14-study-notebook.md) for checks and limits.
