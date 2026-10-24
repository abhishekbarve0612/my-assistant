# Model and voice frontend integration — Codex ownership

The Claude sync is now present at effc1e7 on main, including model/voice source and docs/operations/models.md. Codex is taking the frontend integration: replace the provisional model response adapter with the real nested settings/catalog contract, explain availability/pricing/tool support and active routing, and expose voice preferences and reply read-aloud through the supplied voice routes. Backend routing, provider adapters, migrations and native speech services remain Claude-owned. Preserve the newly merged mail/capture/research UI.

Implementation uses the current design tokens, shared fields/buttons/notices, explicit saved-state confirmation, reversible local drafts and isolated fake tests. No paid model calls, credential changes or personal-data writes are needed for verification. This record supersedes older notes that the backend sync or Git history was absent.

## Delivered

- Models reads primary.chosen instead of treating primary as a string. The catalog uses tier/local/available/price/tools and provider_name. The UI distinguishes saved override, configured model, next serving model and configured fallback; it exposes stage assignments without editing them.
- Paid unpriced entries cannot be selected for a new override. Chat-only models identify unavailable tools, priced entries show per-million-token input/output rates, and a disclosure explains unavailable providers. Existing explicit save/read-back confirmation, draft recovery and uncertain-save handling are retained. Fake fixtures now use the actual wire shape.
- Voice preferences expose enabled, voice, speed, auto_read and language with explicit Save/Discard, retained failed input and server rechecking. Unsaved choices recover across navigation, while stale-base drafts are rejected. Uncertain saves require a reload before another mutation. Reply tone is labeled separately. No audio starts merely by enabling or loading the page.
- Reply read-aloud uses the local audio route when available, otherwise the documented browser synthesis fallback. It cleans Markdown/code/URLs, reads long replies in parts of at most 4,000 characters, offers Stop while preparing or playing, aborts pending work and releases audio URLs. Automatic reading is limited to opted-in, newly completed replies in a visible chat. Old history never auto-plays; closed conversations still expose playback errors.
- Local push-to-talk opens a microphone only after a click, records a browser-supported format, uploads multipart audio once, and appends transcription to the latest message draft. It never posts a chat turn. Cancel, send/retry, navigation, backgrounding and unmount release tracks and ignore late microphone/transcription results. Existing browser dictation remains the fallback when local recording is unavailable.
- The merged Gmail/Capture/Research UI is preserved. Voice preferences and usage details are lazy-loaded beneath static section headings, retaining fragment focus and avoiding a large-entry-chunk warning.

## Verification

- **250 frontend tests passed, zero failed, across 59 files** (26 additions beyond the synced 224-test baseline).
- The new real-shape model and missing voice UI tests reproduced the gaps before implementation. Coverage includes explicit preferences, retained failed input, fallback, read/stop/cancel, fresh-only automatic reading, long-reply chunking, draft-only transcription, permission denial, hidden recordings and late microphone resolution.
- Captured catalog/model/voice JSON from the actual synced FastAPI routes into web/src/api/__fixtures__/syncedModelVoice.ts using disposable demo data, unset credentials and a mocked Ollama probe. The frontend adapters parse these recorded responses in SyncedContracts.test.ts.
- The 25 tests in test_model_providers.py and test_voice.py pass. Initially three failed at SDK construction because inherited SOCKS proxy settings required missing socksio; rerunning only the test process with proxy variables unset passed. No global proxy settings, Python dependencies or backend code changed.
- TypeScript and Vite production build pass. Main JS is about 499 kB (142 kB gzip); Voice settings and Usage details have separate chunks. Strict design audit and git diff --check pass.
- No real model calls, owner preference mutations, microphone access or personal-data writes were used in verification. Real-browser layout, microphone/device audio, local speech-server model compatibility and browser autoplay behavior still need device QA; these are not claimed by unit/contract tests.

## Runtime and handoff

The tracked source is synced. A read-only check found that the existing demo server on port 8000 still returned 404 for /api/v1/models. Its process belongs to this project. Stopping it was attempted once after verifying demo mode and the working directory, but the sandbox returned Operation not permitted; it was left running without escalation. Restart that server from its terminal with .venv/bin/python -m assistant run to expose the newly synced routes. The separate preview uses VITE_FAKE_API=1 and illustrative records.

Changes were delivered as the working-tree diff against effc1e7 and .sync/codex-model-voice-integration.patch, including new files. The subsequent [cost-history and settings completion](2026-10-23-codex-cost-history.md) now supplies detailed reporting and further settings fixes; its cumulative .sync/codex-settings-completion.patch supersedes this snapshot. Older pre-sync cumulative patches are historical; do not reapply them over the merged branch. No commit, push, backend/provider/voice-service modification, credential change or .env change was made.
