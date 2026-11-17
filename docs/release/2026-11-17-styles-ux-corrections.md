# Styles: hands-on usability corrections

The owner identified problems missed by the initial static and browser checks:
More did not behave as a conventional disclosure, short setup controls touched,
Appearance lacked backdrop dismissal, Notebook inherited an overly narrow page
width, Desk's cards stayed in a uniform row, and Rooms' ask area/tiles did not
use their allotted space consistently.

## Corrections

- More uses explicit hidden state, unique disclosure IDs, closes on navigation,
  outside pointer clicks and Escape, and restores keyboard focus on Escape.
  Secondary routes do not reopen it automatically.
- Backdrop dismissal is opt-in for Appearance and short activity/conversation
  options. Busy guards and existing confirmation-dialog behavior remain intact.
- Practice setup has a spaced content sequence and separated footer; actions
  stack on phones rather than touching the subject selector.
- Notebook uses the remaining content width, with a compact page-navigation
  column and a flexible main work area. Reading width no longer constrains the
  whole surface.
- Desk's cards form a staggered cluster across two levels without becoming a
  diagonal staircase or enlarging every sticky note.
- Rooms' textarea fills its peer card and all four room tiles share a height.

## Evidence

Browser checks use the local in-memory demo, with a browser-only empty Notebook
index fixture because the development API does not implement Notebook storage.
All three themes, both modes, and 390/900/1440 widths were exercised (18
combinations). Checks assert closed-menu invisibility, navigation dismissal,
backdrop clicks, selector-to-action separation, Notebook width, Rooms tile and
writing-area geometry, and absence of horizontal overflow/page errors. Actual
open-state and page screenshots were inspected, including Desk's composition.

Screenshots and geometry evidence are outside the repository in
`/Users/abhishekbarve/.codex/visualizations/2026/11/17/01a1e75b-6e6a-7173-9487-e3ddaf25c670/styles-ux-repairs/`.

Independent review found no additional correctness/accessibility issues in the
focused corrections. Typecheck, production build and strict static audit pass;
the existing build chunk-size warning remains. Physical phone keyboards and
real Notebook persistence are not established by the demo browser checks.

Final regression: **171 test files / 809 tests passed**. Navigation tests now
explicitly open More before selecting a secondary destination; they no longer
rely on closed links being accessible. New regressions cover menu dismissal,
Escape focus restoration, backdrop dismissal and busy-dialog protection.
