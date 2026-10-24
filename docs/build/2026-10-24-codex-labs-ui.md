# Scenario labs UI — continuation handoff

Date: 24 October 2026. Owner requested continuation after the DSA and Daily debrief implementation. This closes the missing lab-runner destination in the debrief handoff, using the existing backend at `f8bc576`. No backend source or owner data was changed.

## Available behavior

- Workspace Practice → Open scenario labs. The catalog has ten scenarios; a debrief/day-plan lab task opens its exact workspace and lab at `/workspaces/{workspace}/practice?lab={lab}`.
- Server-defined parameter limits, integer checks, presets and assumptions. Inputs use existing fields, buttons, theme tokens and responsive layout. Opening a lab or applying a preset never runs it.
- Optional numeric prediction before an explicit Run. Labels and units are visible before the first run, so a percentage is not mistaken for a fraction. Computed results, verdicts and prediction feedback come from the server, with no model call or client-side scientific calculation.
- Independent parameter/prediction drafts per workspace/lab. An uncertain request retains the original payload and request ID across navigation; Check original run explicitly retries the backend receipt. Controls stay locked until that outcome is resolved. Inputs and newer pending receipts in another tab are preserved.
- Latest computed result is separate from editable inputs and gets a stale-input notice after edits. Cited historical runs have their own label and settings disclosure; reading them never recomputes a result.
- Lab evidence preserves the exact lab and run IDs in its link. History reads the latest 200 runs of that lab and filters to the current workspace. Missing, older-than-window or other-workspace runs are explicitly unavailable, without substituting a different result.

## Contracts and remaining backend work

`web/src/api/labs.ts` follows the existing catalog, run and history routes. Runs carry `request_id`; automatic transport replay is disabled, while explicit retry reuses the sealed request. The backend's receipt handling prevents duplicate run/practice records.

The catalog currently gives predictable output keys without output labels/units. `labOutputLabels.json` contains only labels and units exported from the checked backend. `scripts/export-lab-output-labels.py` regenerates it without owner data, model calls or network access. The real contract fixture checks the metadata. A future unknown output can still be explored without prediction; prediction stays unavailable until its units are documented. Prefer adding labels/units to the catalog response later so the frontend needs no exported lookup.

At the lab checkpoint, original note-review deep links remained the sole debrief destination gap: the evidence response has a mark/review ID but not the original note ID. The evidence drawer still shows the quote, note and record ID. Backend follow-up: return an owner-scoped note ID/destination from the same filtered evidence query. Do not infer a note ID from a review ID or scan the owner's entire library.

## Verification and independent review

- **429 frontend tests across 91 files passed**, with `NODE_OPTIONS=--no-experimental-webstorage` and `--maxWorkers=4`.
- **17 isolated backend lab tests passed** at `f8bc576`, in addition to the previously recorded DSA/debrief checks. A temporary FastAPI fixture records ten catalog entries, a prediction/result, stored history and stable request replay. No owner database, worker, live model or network service was used.
- Typecheck/production build passed. Main bundle: **490.25 kB / 141.49 kB gzip**; the lab runner loads separately. Strict static UI audit: **zero findings**. Export-script Ruff check and `git diff --check` passed.
- One default-parallel full run timed out waiting for the existing cost-history summary; its seven focused tests passed unchanged, and the complete suite passed with bounded workers. No unrelated cost-history code, test timeout or test configuration was changed.
- Independent static review identified an older-tab retry overwriting a newer pending receipt. The regression reproduced it, and the fix checks persisted state before every dispatch/retry. Completion clears only its own receipt. The reviewer confirmed the fix and the later pre-run units addition without further findings.

Rendered QA remains blocked. The continuation's ephemeral `127.0.0.1` listener again failed with `EPERM`; the Browser skill is available but its associated browser runtime tool is not exposed. Page rendering, screenshots, viewport/virtual-keyboard behavior and device input remain **unverified**. Component tests, the build and static audit do not establish visual correctness.

## Delivery boundary

No original application checkout, personal data, backend source, git index or remote was modified. No dependency install, live evaluation, deployment or publication occurred. Existing frontend edits were preserved.

The new cumulative package is `.sync/codex-dsa-debrief-labs-ui-completion.patch` with its SHA-256 file manifest, based on `f8bc576`. It includes prior frontend work and replaces the earlier cumulative packages; apply it alone to its named base rather than stacking patches. The package excludes backend source, data and `.gitignore`.

Subsequent owner-requested continuation closes that note-review gap. The newer connected package includes additive evidence metadata and exact review/mark navigation; see `2026-10-24-codex-note-review-ui.md`. Current frontend total445 / 93 files and112 isolated relevant backend checks supersede this earlier checkpoint.
