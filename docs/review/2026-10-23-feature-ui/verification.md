# New feature UI refinement — 23 October 2026

Scope: Session aim and parked questions, Thinking partner, Workshops, Decision journal. Preserves API calls, submissions, reviews, and assistance/reference rules. Setup closes and returns focus to its summary only after successful workshop creation or decision saving.

- Browser checked in the isolated fake API preview at 360×800, 768×900, and 1280×900. No real model calls or personal data used.
- Checked workshop creation with owner-written steps, submission and unavailable-review feedback, decision creation and review form, native date field, Thinking partner selection, setting a session aim, and expanded focus disclosures.
- No horizontal document overflow in the checked phone and tablet layouts; console had no warnings/errors.
- Targeted feature tests: 10 passed. Disclosure closure and keyboard focus recovery are covered.
- Full frontend tests: 130 passed, 4 pre-existing failures (draft recovery, uncertain send recovery, source reading, disputed review recovery).
- Type check: the same 2 existing errors in LibraryStudio.tsx:70 and ReviewPanel.tsx:95 concerning the `against` contract.
- Vite production bundle: passed. The full build still requires the existing type errors to be resolved.
- Strict frontend design audit: passed, no findings.
- Independent source review: no actionable regressions found.

Screenshots use illustrative demo data: decisions-desktop.png, workshops-desktop.png, thinking-partner-phone.png.
