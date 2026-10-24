# Model-settings frontend implementation

Date: 2026-10-23. Owner: Codex. Frontend implemented locally at Abhishek's instruction while the Anthropic workstream is paused. Model routing, adapters, migrations and voice mechanics remain Anthropic-owned.

Follow-up status: [the frontend completion record](2026-10-23-codex-frontend-completion.md) supersedes this report’s known frontend failures and lists additional completed UI work.

The backend sync and nested model/voice contract are now integrated; see [the current integration handoff](2026-10-23-codex-model-voice-integration.md). Provisional-adapter and missing-source statements below record the earlier delivery state.

## Delivered behavior

Settings begins with Models: a saved-selection summary, labeled native primary-chat-model select, explicit Save model and Discard changes, and reset to Configured default (PUT primary=null). Provider readiness and pricing are shown only when recognized metadata exists. Unavailable options stay visible and disabled. Missing saved models remain visible rather than silently changing selection. Empty catalogs and missing API routes have useful recovery states and do not prevent using the rest of Settings.

Saving uses the documented PUT /api/v1/settings/model body {"primary": id or null}, then GETs the setting to confirm it. Duplicate submissions are blocked. A lost or unreadable save response requires reloading saved state before another mutation. Failed selections are retained, and the shared local draft system recovers unsaved choices after navigation. A draft whose saved-model base has changed is not restored. Demo mode is labeled and model selection never enables live mode, changes budgets, exposes credentials or tests a provider by making a model call.

## Files and merge boundary

New files:
- web/src/api/models.ts
- web/src/api/fakeModels.ts
- web/src/api/models.test.ts
- web/src/features/settings/ModelSettings.tsx
- web/src/features/settings/model-settings.css
- web/src/features/settings/__tests__/ModelSettings.test.tsx
- web/src/features/settings/__tests__/ModelSettingsIntegration.test.tsx

Small shared-file changes:
- SettingsView.tsx: import/mount ModelSettings before delivery preferences, add Models navigation, and make the page intro accurately cover all settings. Preserve the backend workstream's Gmail/Capture/Research additions when merging.
- api/fake.ts: add FakeModels and delegate its three model-settings routes after existing identity/mutation checks.
- api/contracts.ts: add optional MaterialRef[] against fields to Note and create_note. These correct the two pre-existing type errors; CreateNote already accepts against in the backend schema. No library runtime behavior changed.
- DESIGN.md and UX-CONTRACT.md: record the feature's canonical components, save/recovery behavior and unverified response compatibility. Existing visual tokens and styles.css were not changed.

The local checkout has no .git directory. The additive source patch at .sync/codex-model-settings-frontend.patch can be reviewed/applied in the backend repository. Do not copy older complete shared frontend files over revision 871bacf; merge these small changes with the backend workstream's V4 edits.

## API compatibility requiring a backend-sync check

The endpoint paths and PUT primary body are confirmed by docs/build/2026-10-23-backend-reply-to-codex.md. The detailed contract docs/operations/models.md and implementation of revision 871bacf remain absent here. No live integration success is claimed.

All provisional response handling is isolated in api/models.ts. It accepts a catalog array, {items: array}, or {models: array}; each entry needs a unique nonblank string id. Optional label/provider strings are display metadata. Optional ready (or available) booleans provide readiness; optional cost_kind free|priced|local provides the cost category. Unknown metadata remains unknown. Settings must contain primary as a nonblank string or null. Invalid responses produce a retryable UI error rather than invented model choices. The fake catalog is illustrative and is never used as a live fallback. Adapt this boundary to the actual contract after syncing revision 871bacf; replace provisional fixtures with real recorded response shapes then rerun these tests.

Only primary selection is covered. This change does not implement the cost report or voice UI, and does not change background/light/per-policy assignment controls.

## Verification

- Before edits: 130 web tests passed and 4 failed; typecheck failed on the two against declarations.
- After implementation: full frontend run has 148 passing tests and the same 4 failing tests (152 total). All 18 new model tests pass: six adapter, ten interaction, two Settings integration.
- Existing failures: conversation drafts navigation recovery, uncertain-send request-ID navigation recovery, extracted-source text opening, and disputed-review remount recovery. They were reproduced before this change.
- npm --prefix web run build: passed (includes TypeScript typecheck and Vite production build).
- Strict frontend audit: passed, zero findings. Changed model files contain no native alert/confirm/prompt, raw HTML injection, or non-semantic click targets.
- Tests cover explicit saves, server read-back, null reset, failed selection/discard, missing/unavailable models, missing-route retry, unknown/malformed metadata, unreadable save responses, duplicate-submit prevention, local draft recovery, stale-draft rejection, empty catalog and sibling-preference availability.
- Real browser verification remains incomplete. No callable browser connector was available. The installed Playwright browser launch was rejected by the sandbox's macOS Mach-port permission boundary; no escalation or repeat permission request was made. Responsive and native-popup behavior therefore still need visual review. No screenshots or successful browser checks are claimed.

## Local review

An isolated fake/demo preview was started at http://127.0.0.1:5178/settings using VITE_FAKE_API=1 npm --prefix web run dev -- --host 127.0.0.1 --port 5178 --strictPort. If it is no longer running, use that command to restart it. It uses illustrative model choices and no personal data or paid providers.
