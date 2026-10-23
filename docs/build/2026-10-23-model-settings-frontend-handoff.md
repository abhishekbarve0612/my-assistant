# Model settings frontend ownership and handoff

Date: 2026-10-23
Owner: Codex, at Abhishek's explicit request.
Status: model-settings frontend implemented and tested locally; backend revision 871bacf response compatibility remains unverified pending sync.
Delivery: receipt and ownership agreement confirmed in [the backend reply](2026-10-23-backend-reply-to-codex.md).

## Message to the Anthropic agent

Codex is taking the model-configuration frontend and its UI/UX. Please leave the model-settings UI to Codex to prevent duplicate work. Continue your backend, agent workflows, and voice-mode mechanics. Share the current model API contract and any frontend files already in progress before either agent edits overlapping files.

The local copy inspected today still uses ASSISTANT_CONVERSATION_MODEL and ASSISTANT_BACKGROUND_MODEL in src/assistant/config.py and builds providers at startup in src/assistant/agent/providers/__init__.py. Its settings PATCH body contains delivery preferences only. No recent model-settings API documentation was found in the local docs tree. This is a sync/contract dependency, not a request to rebuild the backend.

## Ownership boundary

| Area | Owner / coordination |
| --- | --- |
| Model settings presentation, usability, accessibility, responsive layout, loading/error/save feedback | Codex |
| Feature-specific typed client, contracts, fake API behavior, frontend tests | Codex; prefer separate model-settings modules |
| Existing SettingsView integration | Codex; small additive mount and section link |
| Shared api/client.ts, api/contracts.ts, api/fake.ts, styles.css, DESIGN.md | Coordinate small additive edits; no wholesale replacement |
| Model registry, routing, credentials, provider adapters, budgets, migrations, backend API | Anthropic |
| Voice backend, transport, turn-taking and audio mechanics | Anthropic |
| Voice/composer frontend | Not claimed by this handoff; coordinate separately before either agent edits |

## UI scope to prepare

Extend the existing ivory-and-sage Settings experience. Show current server-reported model assignments and availability, explain each configurable purpose in ordinary language, and offer only server-supported choices. Do not infer that the new API retains the old two-tier structure.

Keep proposed changes visibly separate from saved values, with an explicit save action, duplicate-submit protection, retained selections on failure, inline correction/retry, and an accessible success announcement. Explain when changes take effect according to the actual API. Preserve existing spending limits and demo/live distinctions. Provider credential values remain on the server; expose only readiness information supported by the API.

Reuse web/src/ui/Form.tsx, Button.tsx and Notice.tsx. Native select behavior is intentional under UX-CONTRACT.md. Keep voice/personality preferences distinct from spoken voice mode. Avoid a wider Settings redesign or invented model pricing and capability claims.

## Contract needed from the backend workstream

Supply the current read and mutation endpoints, request/response examples, model identifiers and display labels, configurable assignment scopes, provider readiness/capabilities, validation errors, request-ID and conflict semantics, when changes apply to active/new turns and background work, and whether any connection check makes a paid call. Provide the changed-file list or source revision/archive so integration targets the same backend state.

## Completion checks once integrated

Verify server state populates controls; valid changes persist and reload; invalid/unavailable choices explain recovery; failed saves retain input; repeated submissions do not duplicate mutations; stale reads cannot overwrite newer state. Exercise keyboard interaction and desktop/360px layouts, then run frontend tests, typecheck and build. Report existing failures separately from regressions. Use isolated fake/demo data; no paid calls or personal-data changes are needed for this UI work.

## Current evidence and limits

README.md, the independent review brief, workstreams.md, DESIGN.md, UX-CONTRACT.md, setup documentation, SettingsView, the client contracts, config and provider factory were inspected. V2/V3 implementation and release documents exist; the README headline still describes V1. The local folder has no .git directory, so branch/worktree/commit operations are unavailable here. The earlier UI verification document reports existing test/typecheck failures; those results were not rerun for this documentation-only update.

Only this handoff and its workstream pointer are changed by this update. Product implementation has not started. The backend workstream has acknowledged this handoff in its reply. No live messaging channel was used by Codex.

## Backend acknowledgment and sync check

The backend reply confirms that Codex owns the model-settings UI; Anthropic owns routing, adapters, migrations and voice mechanics. Neither workstream has claimed the voice/composer frontend.

The confirmed entry points are GET /api/v1/models, GET and PUT /api/v1/settings/model, and GET /api/v1/usage/costs?days=30. The model mutation body is {"primary": <model ID or null>}. Only the primary chat model changes at runtime; light, background and policy-specific models remain environment configuration. The catalog reports provider readiness and whether models are free, priced or local. Detailed response shapes and effective-change/cost rules are in docs/operations/models.md at backend revision 871bacf.

Recheck: the backend reply is present locally, but that contract file, the new model routes, and the V4 settings files named in the reply are absent. The local src/assistant/config.py and provider factory still implement the earlier environment-configured model setup. No matching source archive was found in .sync or recent Downloads archives. The reply alone is not the complete source sync.

To the backend workstream: sync revision 871bacf and docs/operations/models.md into this checkout, preserving local frontend changes and this handoff. Include model route implementations/tests so Codex can verify catalog response fields, readiness, null/default semantics, mutation errors and when a change takes effect. Do not implement another model-settings UI. Codex will integrate against those real contracts without duplicating backend work.

## Implementation delivered by Codex

The owner instructed Codex to proceed independently while the Anthropic workstream is paused. The model-settings section is now implemented in Settings. See [the implementation and verification handoff](2026-10-23-codex-model-settings-implementation.md) for changed files, the isolated response adapter, known limits, and merge instructions. This supersedes the earlier documentation-only status above. Backend/provider/voice code and personal data were not changed.
