# Optional Oxyy Provider Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a selectable Oxyy gateway while preserving existing model configuration.

**Architecture:** Register a separate OpenAI-compatible provider and server-side key.
Reuse the catalog, adapter, model picker and paid-call ledger. Require explicit catalog
entries and Oxyy token prices rather than discovering models or changing defaults.

**Tech Stack:** Python 3.12+, Pydantic settings, httpx2, FastAPI, pytest.

**Spec:** `docs/superpowers/specs/2026-11-02-oxyy-provider-design.md`

## Global Constraints

- The existing providers, credentials, defaults and saved model choices must keep working.
- The default endpoint is `https://api.oxyy.ai/v1`, overridable with `ASSISTANT_OXYY_URL`.
- Demo mode never dispatches Oxyy calls. Unpriced paid models remain blocked.
- No paid calls, personal data changes, or original-app edits.

## Review Focus

- An OpenAI key must never satisfy a missing Oxyy key, or vice versa.
- A saved Oxyy choice must be replaceable with a direct model through the existing API.
- Background/light/policy routing must remain independent of the selected chat model.
- Missing usage and provider failures must retain existing conservative accounting.
- Oxyy catalog prices must remain separate from the direct model's token prices.

## Task 1: Provider registration and routing

**Files:** Modify `src/chatty/providers/catalog.py`, `src/assistant/config.py`,
`src/assistant/agent/catalog.py`; create `tests/test_oxyy_provider.py`.

**Interfaces:** Settings exposes `oxyy_api_key: SecretStr | None`,
`oxyy_url: str`; Catalog accepts `oxyy` entries and builds the existing adapter.

- [x] Add tests for configuration, key isolation, catalog price isolation, routing and rollback.
- [x] Run the tests and confirm failure because Oxyy is not registered.
- [x] Add registry, settings, catalog key/URL wiring without changing existing defaults.
- [x] Verify mocked streaming/tool/structured/error behavior and the existing provider tests.

## Task 2: Setup and verification

**Files:** Modify `.env.example`, `docs/operations/models.md`,
`docs/operations/setup.md`, `README.md`.

- [x] Document explicit opt-in, catalog prices, per-stage setup and rollback, including saved choices.
- [x] Run the backend suite and relevant lint checks, inspect the scoped diff.
- [x] Obtain an independent review of the scoped changes and resolve required issues.

## Execution record

The owner's “Okay, do that” authorizes implementation of the separate-provider approach.
Work in place on the existing feature branch and touch only the files above; preserve
the unrelated working changes. Do not stage, commit, merge, restart the live app or edit
the real `.env`. Baseline provider checks run before implementation.

- Baseline provider checks: 33 passed.
- Initial Oxyy checks: 11 failed for missing registration/settings, then passed after wiring.
- Independent review found inherited direct-model billing on provider overrides. Three
  regressions reproduced it; Oxyy overrides now clear inherited prices and cannot be free.
- Final Oxyy checks: 17 passed, including real conversation budget admission and ledger
  reconciliation through mocked HTTP. Scoped lint and whitespace checks pass.
- Independent correction review: six billing regressions passed; no remaining material findings.
- The first full backend run passed 1,317 tests, with two skipped and 20 local-server
  fixture permission errors. The final full run with local test-server access passed:
  **1,343 passed, two skipped** in 174.75 seconds.
- Project-wide lint reports 60 existing errors outside this change; leave them untouched.

## Follow-up: genuine free Oxyy models

The owner approved this adjustment after clarifying that free models may be distinct
from starter credits. Use the test-first workflow in this chat; retain current defaults
and the existing provider adapter. No real `.env` edits or live model calls.

- [x] Test acceptance of explicitly free, zero-priced entries and rejection of missing or
  nonzero prices; verify a full free turn without spending limits and rate-limit errors.
- [x] Watch the new acceptance tests fail, then replace the blanket premium-only guard
  in `src/assistant/agent/catalog.py` with explicit zero-price validation.
- [x] Clear inherited billing fields when an existing Oxyy entry changes model; test that
  a paid replacement cannot inherit a former free entry's classification or zero price.
- [x] Update `.env.example`, model/setup instructions and review the scoped change.
- [x] Run the focused provider checks, scoped lint, and full backend tests.

Follow-up evidence: work is on `codex/oxyy-free-models`. The five new acceptance/model
replacement cases failed before the correction. All 62 focused provider checks pass;
the changed Python files pass lint and the diff passes whitespace checks. Independent
review found no material issues. The full backend run passed: **1,355 passed, two
skipped** in 183.09 seconds. The existing
unmetered turn-summary status is preserved; underlying free token counts and zero
charges are verified directly. The real `.env` and live model services were not touched.
