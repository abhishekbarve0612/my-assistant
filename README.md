# Personal Assistant

An independent personal assistant for learning, coaching, deliberate practice, and a growing HTML study library, with a personal "Me" mentor. The working name is descriptive; branding is not decided.

**Current stage: V4 built in demo mode (23 October 2026).** V1 to V4 are implemented: V4 adds a leaner agent (traces, cache-friendly history, tools per role, a light model tier, batches for background work, long-thread summaries), Brave search with the app's own page reader, read-only Gmail for one label, and a capture bookmarklet. The deterministic checks pass in demo mode: 681 backend tests, 124 web tests and 65 scripted evaluations. Live runs (model, Brave, Google) still need the owner's credentials. See [the V4 release evidence](docs/release/v4-evidence.md) and the earlier [V1](docs/release/v1-evidence.md), [V2](docs/release/v2-evidence.md) and [V3](docs/release/v3-evidence.md) notes. Nothing has been deployed or pushed to a remote.

## Run it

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

For web development with hot reload, run `npm --prefix web run dev` (http://127.0.0.1:5173, proxied to the API).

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

- `src/assistant/` is the backend: FastAPI, SQLite, and one background worker. Each feature is its own package (`library`, `sources`, `retrieval`, `coaching`, `reminders`, `calendar`, `learning`, `continuity`, `mentor`, `research`, `lifecycle`, `agent`, `conversations`). `features.py` wires the hooks between them.
- `web/` is the React and TypeScript client. `DESIGN.md` describes its design.
- `evals/v1/` holds scripted behaviour cases and their runner.
- `docs/` holds the specification, roadmap, plan, operations guides, and release evidence.

## Read in this order

1. [Product and architecture specification](docs/superpowers/specs/2026-10-22-personal-assistant-design.md): intended behaviour, V1 scope, architecture, data ownership, contracts, and acceptance criteria.
2. [Versioned roadmap](docs/roadmap.md): V1 through V5. V2 is interview practice and the phone companion.
3. [V1 implementation plan](docs/superpowers/plans/2026-10-22-v1-implementation.md): the 22 tasks. [docs/build/workstreams.md](docs/build/workstreams.md) shows how they were built in parallel.
4. [V1 release evidence](docs/release/v1-evidence.md): what was checked, how, and what is still open.

Revision 1 of the plan is kept in `docs/archive/2026-10-22-pre-review/`. The earlier [architecture proposal](docs/architecture/2026-10-22-assistant-proposal.md) and [capability brainstorm](docs/architecture/2026-10-22-capability-brainstorm.md) preserve the exploration that came before the plan.

## Source reuse

The Chatty foundation was copied by `scripts/import-foundation.py` from an explicit allowlist. `docs/architecture/source-manifest.json` lists every copied file and its hash. Learning Assistant and Web Notes served as behavioural references. Web Notes folders are read, never written. The source applications and their personal data stay separate.
