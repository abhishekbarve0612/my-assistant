# Optional Oxyy model gateway

The owner approved adding Oxyy as a separate optional provider on 2 November 2026.
The existing providers, credentials, defaults and saved model choices must keep working.

## Approach

Add `oxyy` to the provider registry and reuse `OpenAIToolsModel` for Chat Completions.
Read `OXYY_API_KEY` (also `ASSISTANT_OXYY_API_KEY`) server-side. The default endpoint is
`https://api.oxyy.ai/v1`, overridable with `ASSISTANT_OXYY_URL`.
Models are explicitly added through the existing `ASSISTANT_MODELS` catalog, including
their Oxyy prices and tool/schema capabilities. Do not copy direct-provider prices or
make network requests to discover models during startup. Oxyy calls have distinct
`oxyy:<model>` usage identities and remain subject to the existing paid-call budget rules.
Oxyy entries default to metered accounting. An existing model changed to Oxyy loses its
inherited price and free-tier classification; only explicitly supplied Oxyy prices are used.

The owner subsequently approved support for genuinely zero-priced models. Allow
`tier: "free"` only with an explicit price whose input/output rates are zero and whose
cached-input rate is omitted or zero. This is trusted owner configuration, not automatic
verification of the provider's live pricing. Free starter credits do not make a metered
model free. Changing an existing Oxyy entry's model must clear inherited billing settings
before applying explicit overrides, so a replacement paid model cannot inherit free status.
Free entries report zero cost and require no app spending budget, using the existing
free-provider path. Keep model IDs explicit; no undocumented pool selector, free-model
count, fixed five-request limit, automatic discovery or automatic paid fallback is added.

The alternative of replacing the global OpenAI endpoint would obscure routing and mix
credentials/prices; a global Oxyy routing switch would unnecessarily change every stage.
Separate entries let chat, background, light and policy models mix direct and gateway use.

## Reversibility and limits

Selecting an existing direct model restores chat immediately. Restore any Oxyy stage or
policy settings in `.env` and restart to restore those too. A saved chat choice takes
precedence over `.env`, so clear or change it before removing Oxyy configuration.
Adding a key alone must not change routing. Demo mode never dispatches Oxyy calls.

Use configured token prices for estimates and budget reservations for metered models; do not claim to
reconcile Oxyy's `usage.cost` invoice field. Unpriced paid models remain blocked.
Use the app's existing function tools and external search, without claiming native
Anthropic server search or batch discounts through this adapter. Voice and embeddings
are outside this change. No paid calls, personal data changes, or original-app edits.

## Acceptance

Exercise key isolation, blank keys, endpoint override, model listing and switching back,
per-stage routing, demo mode, paid/unpriced handling, streamed text, tool results,
structured output and provider errors through mocked HTTP. Existing provider tests pass.
Also cover free entries with and without zero prices, rejection of nonzero free pricing,
model replacement, free turns without budgets, and rate-limit errors without paid fallback.
