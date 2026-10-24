# Note-review evidence links — continuation handoff

Date: 24 October 2026. Owner requested continuation of the DSA/debrief UI integration. This closes the original-note-review destination gap documented in the earlier handoffs.

## Connected behavior

Debrief evidence opens `/library/notes/{note}?review={review}&mark={mark}`. The existing note reader loads that exact saved review, including older reviews, and focuses the cited mark. Missing/empty/mismatched review IDs never select a newer review automatically. A missing mark is explicitly reported within the selected review. Even a single saved review is available for explicit selection when a citation cannot be resolved.

Manual saved-review selection updates the URL and removes the previous mark. Explicitly requesting a new review navigates to that new review/job; opening an existing citation only reads stored data. Normal note reading retains its latest-review behavior. Earlier-server evidence responses without note metadata retain the readable quote and unavailable-link explanation.

Query/note navigation invalidates obsolete reads and pending focus. Request, cancellation, acceptance and dispute callbacks are guarded so an older response cannot replace the current selection or invoke a stale acceptance callback. Existing request/accept/dispute behavior remains subject to its normal explicit actions and backend checks.

## Narrow backend bridge

Earlier phases were frontend-only. This continuation makes one independently reviewed exception: `src/assistant/debrief/evidence.py` adds `note_id` and `review_id` to note-review evidence entries from the same filtered SQL row. It changes no schema, mutation route, pattern rule, evidence selection or item identity. Existing owner/workspace/personal/dispute filtering remains in place; the note-review GET route independently verifies note/review association.

The frontend declares both metadata fields optional for older servers. It does not guess note IDs from review IDs, scan other notes, or add a new destination resolver service.

## Verification

- **445 frontend tests across 93 files passed**, with `NODE_OPTIONS=--no-experimental-webstorage` and `--maxWorkers=4`.
- **112 relevant backend tests passed** against a temporary-database checkout plus the scoped metadata patch: debrief/service/routes, note reviews, library/recovery, DSA and labs.
- Typecheck/production build passed. Main bundle: **492.17 kB / 142.00 kB gzip**. Strict static UI audit: **zero findings**. Scoped Ruff and `git diff --check` passed.
- `web/src/api/__fixtures__/note-review-citation-contract.json` records actual saved-note/review/mark shapes, metadata and mismatched-note HTTP 404 refusal. It uses deterministic saved data in an isolated FastAPI app, with no worker, model call, network service or owner database.
- Citation regressions cover older reviews, missing/empty IDs, mark-only links, missing marks, another note's review, stale reads, URL selection, full library routing/focus, old-server fallback, explicit new review requests, sole-review recovery and stale acceptance callbacks. Existing recovery/mark suites pass.

Independent design review approved the additive projection and exact-citation behavior before implementation. Implementation review found two edge cases: a stale acceptance callback and an unavailable citation with a sole saved review but no selection control. Both reproduced as failing regressions, were fixed, and received scoped confirmation without remaining findings.

Browser screenshots, device/keyboard behavior and rendered layout remain unverified. The environment refuses local preview listeners (`EPERM`) and exposes no browser-control runtime. Component focus checks, the static audit and build do not substitute for browser verification.

## Package and ownership

The cumulative package is `.sync/codex-dsa-debrief-connected-ui-completion.patch` plus its SHA-256 file manifest, based on `d3a68cc`. The checkout advanced externally during packaging with separate project-practice backend work. Web source, note-review routes and the debrief evidence collector were unchanged by that work; current-base verification is recorded below. It includes previous frontend work, the lab label export script, and the two explicitly scoped backend files (`evidence.py`, `test_debrief.py`). It replaces earlier cumulative packages; apply it alone to the named base rather than stacking them.

No original reference checkout, owner data, git index or remote was modified. No dependency installation, live paid evaluation, merge, commit, push, deployment or publication occurred. The backend change is limited to the read projection above; this package must not be described as entirely frontend-only.

Current-base recheck: the same 112 relevant backend tests passed in an isolated archive of `d3a68cc` with only the additive projection/test copied in. The 445 frontend checks remain valid because the intervening commits changed no web source. The connected patch and file hashes were checked against the current base.
