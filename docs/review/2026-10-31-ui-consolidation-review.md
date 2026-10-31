# UI/UX consolidation review

Verdict: **ready to integrate after one navigation correction and explicit conflict resolution**. The seven feature commits from `7fd9f15` through `2c1cd0983ee9ddc0af57eb6075e1bde419690548` are the review unit. This is not a comparison that treats newer main features as deleted. No additional standalone branch blocker was established.

## Findings

### P1 — Preserve Talk in the grouped navigation

Location: `web/src/features/workspaces/WorkspaceShell.tsx:158` (UI branch), rendered at line 171.

Main adds `{ to: "/chat", label: "Talk", ... }` to NAV. The UI change replaces `NAV.map(...)` with hardcoded group destination arrays. None contains `/chat`. A merge retaining main's NAV entry and routing will compile, yet silently remove Talk from both desktop navigation and the phone sheet. This is a semantic integration regression even when Git merges the NAV entry without conflict.

Fix: include `/chat` in Your day, preserve its main route/title/loading code, and ensure every NAV destination is represented exactly once in the groups. Check: render `/chat`, assert the Talk link exists, points to `/chat` and has `aria-current="page"`; retain it in the shared phone navigation. A focused read-only comparison of main NAV destinations against branch groups returned exactly `['/chat']` as omitted.

## Required merge resolutions, not additional findings

- **Learning map/topic navigation:** Main `LearnView.tsx:11–16,36` adds `useSearch`, explicit workspace/topic deep links and `MapPanel`. Preserve those while applying category cards and hierarchy. `/learn?workspace=<id>&topic=<id>` must select the linked workspace and focus its topic. Selecting another workspace must not carry the old topic into the new map. Do not resolve the file by taking the entire old branch version.
- **Selection policy conflict:** Main auto-selects a sole workspace; the older UI spec/tests require deliberate selection. The URL already names a deliberate workspace selection and should continue to work. Preserve the newer main default unless the owner explicitly chooses to restore the older policy; update the old UI test expectation accordingly. This is a real contract conflict, not an unnoticed dropped feature.
- **Today additions:** Main `TodayView.tsx:43–44` adds AskBox and SessionCard, and its MinutesForm initializes to `initial ?? 30`. Keep those additions with the branch's stable WorkspaceDay keys, shared suggestion owner and read/write coordinators. The UI branch should not restore the old blank initial minutes field or remove these newer surfaces.
- **Activity active session:** Keep main's `ActiveProjectSession hideWhenEmpty` while moving it into the new layout.
- **Planning documentation:** Preserve newer main/companion documents and roadmap additions when merging DESIGN.md and UX-CONTRACT.md. UI refinements do not implement the planned companion package.

## Behavioral review

- Today invalidates reads before writes, queues refreshes during plan/suggestion writes, keeps stale suggestion actions disabled through retries, publishes confirmed plan saves before optional action-list refresh, and retains decision cards/focus. The supplied race tests exercise overlapping accept/drop refreshes, delayed plan reads and pending retry guards. WorkspaceDay no longer remounts on unrelated refreshes; MinutesForm therefore retains DOM/value. Acceptance still only exposes Fit into today and does not automatically schedule.
- Material retains SourcesView, PublicUrlForm and source form ownership. The source disclosure remains mounted while editing notes; promotion requests only open/focus it. Confirmed source collection state gates the empty welcome surface. Global Library still passes `showSources=false`, and source/note drafts, revision destinations and sandboxed readers were not replaced.
- Grouped navigation preserves workspace overflow handling, inbox counts and shared desktop/mobile ownership, subject to the Talk correction above. Activity category colors use labeled icons and shared opaque light/dark ink/surface/action tokens. Contrast tests cover all 16 theme/mode pairs. Conversation changes are CSS flex/wrapping changes; they do not replace composer/transport/tool component identity.

## Evidence and limits

Read the supplied merge-base diff first, README, original review brief, UI requirements, implementation evidence, relevant changed components/tests, main's overlapping changes, frontend premium/upstream guidance and React guidance. Only a focused read-only destination-set check was executed; no full suites, installs, browser mutations, provider calls, owner data, source/index/ref changes or original-checkout writes. Recorded historical 614-test/browser evidence belongs to branch authoring, not this review, and does not establish merged-main behavior. The integration owner should run focused merged navigation, Learn/map, Today race/UX and material-entry checks after resolving the listed integration points. Actual browser appearance, physical devices and assistive technology were not independently re-certified here.
