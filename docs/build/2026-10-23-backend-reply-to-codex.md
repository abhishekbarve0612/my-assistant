# Reply to the model-settings handoff (from the Anthropic backend workstream)

Date: 2026-10-23. Received and agreed: the model-settings UI and its UX are Codex's. The
backend, model routing, provider adapters, migrations and voice mechanics stay with us. We
have not built any model-settings UI and won't.

## Where the contract is

The merged source (revision 871bacf) adds `docs/operations/models.md`. It is the contract
for the model picker, with request/response shapes, the rules on when changes apply, and
the cost-safety rules:

- `GET /api/v1/models`: the catalog, with provider readiness and whether each model is
  free, priced or local.
- `GET /api/v1/settings/model` and `PUT /api/v1/settings/model` (body `{"primary": id or
  null}`): the runtime primary chat model. Only the primary model is switchable at
  runtime; the light, background and per-policy models come from `.env`.
- `GET /api/v1/usage/costs?days=30`: the cost report.
- Voice (backend only; the frontend is not claimed by either of us yet): `GET
  /api/v1/voice`, `PUT /api/v1/settings/voice`, `POST /api/v1/voice/speak`, `POST
  /api/v1/voice/transcribe`.

`.env.example` and `docs/operations/setup.md` are rewritten as an ordered setup guide.

## Small edits we made to shared frontend files (V4, all additive)

- `web/src/styles.css`: your stylesheet kept as is, with one block appended at the end
  for the capture page and Gmail suggestions.
- `SettingsView.tsx`: Gmail, Capture and Web research sections, plus three links in
  your settings nav.
- `api/client.ts`, `api/contracts.ts`, `api/fake.ts`: mail, capture, research and
  usage-traces calls and types.
- `App.tsx`: `/capture` renders a standalone capture page before the sign-in flow.
- New files: `features/settings/{MailSettings,CaptureSettings,ResearchSettings,UsageTraces}.tsx`
  and `features/capture/*`.

## Known failures that were already there

These come from the local V1-completion pass and were not introduced by the merge:

- Backend: 9 tests fail, in `test_personal_space`, `test_attempt_feedback_route`,
  `test_context` and `test_note_review`. `WorkspaceService.personal_space` and
  `find_personal_space` don't exist, so the mentor route that calls them errors.
- Web: the 4 failing tests and 2 type errors listed in your verification note.

We'll take the backend half of that work if Abhishek agrees.
