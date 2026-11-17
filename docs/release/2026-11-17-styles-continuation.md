# Three-style continuation — delivery evidence

Date: 2026-11-17. Branch: `codex/styles-continuation`.

Implements the owner-approved [continuation proposal](../build/2026-11-17-styles-continuation-review-plan.md) and [execution plan](../superpowers/plans/2026-11-17-styles-continuation.md). The owner supplied Today screenshots for Rooms, Companion dark and Desk; all three remain selectable styles of the same application.

## Delivered

- Study subject cards with saved next steps, bounded bookmark loading, retry/fallback, subject creation and search.
- A single Conversation options dialog for reply role, settings, creation, Focus, material beside (at supported widths) and reading width. Study modes remain visible; composer, log and stream ownership stay in place.
- A decorative question-position ring beside the existing drill state; Companion uses real streaming/completion state for small face expressions.
- Notebook room heading, styled search/subject controls, primary New page, secondary management, material-note creation and Saved reading entrances. Authored ink uses semantic app-mode tokens. Page IDs are no longer draft labels.
- Write and letter paper treatments in all styles; Read letters and correspondent links. Write's badge exposes letter-only unread counts visually and through an accessible description; Inbox keeps the combined count.
- Practice activity choices before subject selection, with valid deep-link context and map/project continuation preserved. Card selection does not start work.
- Friendly folded Settings groups, direct section lookup and preserved recovery anchors. Model, spending, editor and connection configuration stays in Advanced; Your data remains separate.
- Shared room/empty-state presentation and a consistency pass on Notes, Saved reading, interview, DSA, project setup, Inbox and Me. Today retains its three original compositions; terminology now uses subjects.
- Updated DESIGN.md to describe the current three-style system and distinguish superseded historical guidance.

## Verification

| Check | Result |
| --- | --- |
| Frontend typecheck | Pass |
| Full Vitest suite | 169 files, 806 tests pass |
| Latest navigation/unread regression checks | 8 tests pass |
| Production build | Pass; existing large-chunk warning remains |
| Static UI contract audit, strict | 0 errors, 0 warnings |
| Diff whitespace check | Pass |
| Independent review | Two findings corrected and regression-tested; reviewer confirmed fixes |

Browser testing used the local in-memory demo at `http://127.0.0.1:5174`, bundled Playwright with a temporary headless Chrome profile. The Browser plugin was unavailable; BrowserAct workflow startup was blocked by its local log-directory permissions. No existing user browser profile was used.

The visual matrix captured Study, conversation, Notebook, Write, Practice and Settings in every style, light/dark mode and 390/1440px width: 72 screenshots, with no horizontal overflow or JavaScript page errors. Additional checks exercised the activity subject picker and conversation options at 768px, navigation/More at 900px, direct model-settings reveal, real Focus draft preservation, all three theme switches on the same Write editor node, and reduced motion. Today captures were also compared with the supplied reference direction.

Screenshots and the machine-readable matrix are stored outside the repository at:
`/Users/abhishekbarve/.codex/visualizations/2026/11/17/01a1e75b-6e6a-7173-9487-e3ddaf25c670/styles-continuation/`.

## Limits

The development fake API has no Notebook index route. Successful Notebook entrance screenshots therefore use a browser-only empty NotebookIndex fixture; the ordinary error state was also inspected before that fixture. Existing Notebook editor/save/recovery component suites passed, but this browser pass does not establish end-to-end persistence with the real server.

These checks cover demo data and desktop Chrome emulating phone widths, rather than physical phone keyboards or the packaged Mac app. No live model calls, backend changes, personal-data operations, merge, push or deployment occurred. The unrelated root package-lock.json remains untouched.
