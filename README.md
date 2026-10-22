# Personal Assistant

An independent personal assistant for learning, coaching, deliberate practice, and a growing HTML study library. The working name is descriptive; branding is not decided.

**Current stage: planning, revision 2. No application implementation has started.** The user approved the capability direction on 22 October 2026, requested a formal review package, and on the same day completed an independent review. Revision 2 of the specification, roadmap, and V1 plan incorporates that review and the owner's decisions: a Learning side plus a personal "Me" mentor, study guides plus owner-written notes with marked review, live read-only source folders, reminders with Google Calendar delivery, local-only V1 on the Mac, and interview practice moved to V2. Revision 1 is kept in `docs/archive/2026-10-22-pre-review/`. Implementation starts only after the owner approves revision 2.

## Read in this order

1. [Product and architecture specification](/Users/abhishekbarve/experiments/my-assistant/docs/superpowers/specs/2026-10-22-personal-assistant-design.md): intended behavior, V1 scope, architecture, data ownership, contracts, and acceptance criteria.
2. [Versioned roadmap](/Users/abhishekbarve/experiments/my-assistant/docs/roadmap.md): V1 through V5 (V2 is now interview practice and the phone companion), all ten agreed capabilities, later candidates, dependencies, and promotion criteria. Versions express delivery order rather than dates.
3. [V1 implementation plan](/Users/abhishekbarve/experiments/my-assistant/docs/superpowers/plans/2026-10-22-v1-implementation.md): 22 ordered, testable implementation tasks and exact interfaces.
4. [Independent review brief](/Users/abhishekbarve/experiments/my-assistant/docs/review/2026-10-22-review-brief.md): review questions, known trade-offs, and the requested feedback format.

The earlier [architecture proposal](/Users/abhishekbarve/experiments/my-assistant/docs/architecture/2026-10-22-assistant-proposal.md) and [capability brainstorm](/Users/abhishekbarve/experiments/my-assistant/docs/architecture/2026-10-22-capability-brainstorm.md) preserve exploration. The formal specification supersedes their architecture and delivery choices where they differ.

## Intended source reuse

- Chatty: `/Users/abhishekbarve/experiments/chatty` — selected conversation, model-provider, usage-accounting, and client foundations.
- Learning Assistant: `/Users/abhishekbarve/my-projects/ai-projects/learning-assistant` — selected extraction, retrieval, and source-context behavior.
- Web Notes: `/Users/abhishekbarve/learning/notes/web` — library contracts, folder operations, reading conventions, and HTML extraction behavior.

Implementation will produce a separate application in this directory. Source applications and their personal data remain separate. Existing source code has been inspected, not copied. This directory is not yet initialized as a Git repository; source import and repository setup belong to the first implementation task.

## Review status

The independent review is complete and its findings are incorporated in revision 2. The review itself lives in the owner's "Assistant plan review" document. No deployment, recurring automation, or external publication has been created.

## Running (development)

Requires Python 3.12+ with [uv](https://docs.astral.sh/uv/) and Node 20.19+ for the web client.

```sh
uv sync                      # backend dependencies
uv run python -m assistant run   # API on http://127.0.0.1:8000 (demo mode, no credentials)
npm --prefix web ci
npm --prefix web run dev     # web client on http://127.0.0.1:5173, proxied to the API
```

Checks: `uv run pytest -q`, `uv run ruff check src tests scripts`, `npm --prefix web run typecheck`, `npm --prefix web test -- --run`.

The Chatty foundation was copied by `scripts/import-foundation.py` from an explicit allowlist; `docs/architecture/source-manifest.json` lists every copied file and its hash.
