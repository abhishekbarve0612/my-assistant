# Conversation feedback audit delivery evidence

Date: 2026-11-08. Local feature branch: `codex/feedback-audit`.

## Delivered behavior

- Manual audit controls in Settings; initial archive scan and incremental subsequent runs.
- Fixed run snapshots, chronological bounded units with overlap, fair inter-thread work,
  and explicit coverage gaps for oversized exchanges.
- Personal instruction suggestions and app improvement backlog from one extraction call.
- Exact quote/reference validation, recorded diagnostics with uncertain causes labeled,
  preserved extraction version, recovery/recurrence grouping and persistent review states.
- Existing worker leases, explicit run allowance plus session/day spending admission,
  resumable partial results, cancellation, uncertainty protection and deduplicated publication.
- Generic Inbox summaries and scoped source/result reads. Source changes/deletion invalidate
  derived findings; in-flight results recheck current source generations before publication.
- Editable/copy-only instructions, a supported workspace preference destination, explicit
  proposal/Remember flow, and clearly labeled unsupported destinations.

## Verification

- Initial full backend run: **1,409 passed, 2 skipped, 20 environment errors**. The errors
  were local HTTP test servers blocked from binding sockets in the restricted environment.
  Rerunning `tests/test_url_sources.py tests/test_web_research.py` with local socket access:
  **31 passed**. No paid provider was used.
- Fresh focused audit/job/lifecycle checks and final UI checks: see final verification below.
- Full frontend suite after integration-selector corrections: **155 files, 761 tests passed**.
- Build includes TypeScript checking and production bundling; completed successfully, with
  the existing large-chunk advisory.
- Changed backend modules and audit tests pass Ruff. Repository-wide Ruff reports **60
  existing findings in unrelated, unchanged files**; those were left untouched.
- Strict frontend contract audit: zero findings.
- Browser checks on a disposable app at `127.0.0.1:8786`: manual empty-run completion, sample
  result rendering, instruction copying, opening the real preference panel, Inbox delivery,
  and 1280×800 / 375×812 layouts. Narrow document width matched 375 px; captured console
  logs contained no errors/warnings. Sample results were authored fixtures, not evidence of
  real-model extraction quality. Screenshots: `/private/tmp/audit-desktop.png` and
  `/private/tmp/audit-mobile.png`.

## Limits

No audit was run over the owner's conversations and no live paid evaluation was run.
Semantic feedback detection and instruction usefulness need a representative human-labeled
sample and an explicitly capped live trial. Historical exact prompt/context manifests are
unavailable; inferred causes stay qualified. Uncertain paid dispatches require reconciliation,
not blind retry. Oversized individual exchanges are reported as unreviewed while other work
continues. This feature supplies an internal backlog, not a public voting board or automatic
prompt updater. Account-wide and Me custom-instruction editors are not added.

The original applications and unrelated user changes were preserved. Delivery is local;
there was no push or deployment.


## Final verification

- Audit, worker, route, general job and data-lifecycle tests: **52 passed**.
- Latest focused frontend checks, including preference paste/confirmation, request recovery,
  dismissed feedback and completed-result refresh: **15 passed**.
- TypeScript and production build: passed. Changed backend lint: passed.
- Strict frontend static audit: zero findings.
