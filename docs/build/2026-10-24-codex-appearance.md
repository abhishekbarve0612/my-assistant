# Appearance presets — Codex handoff

## Delivered scope

The owner corrected the reference from Notes to **DIY Projects**. Codex adapted that project’s Vellum, Cobalt, Brutal, Grid, Studio, Atelier and Garden themes and retained the original Assistant appearance as Desk. The local Hallmark skill informed structural variety. No backend feature or model workflow changed.

The presets include their own palettes, display/body fonts and control shapes. Layout changes include Studio’s wide-screen masthead, Atelier’s narrow reader and horizontal thread index, Cobalt’s compact desk and Grid’s inset cells. The mobile menu and conversation scroll/composer boundaries remain in their existing components. Structural selectors are rooted at html; picker previews only scope tokens.

Settings → Appearance has native radio groups for eight themes and Light/Dark/System. Desktop and phone navigation have Appearance shortcuts to the stable settings anchor. Choices apply immediately, persist only on this device, synchronize across tabs and follow OS changes in System mode. Blocked storage applies the selection for the current session with a visible explanation. Startup restoration validates the saved allowlist before CSS paints. Theme changes do not remount editors or submit writing.

All eight new font files are local Latin subsets with their original SIL licenses, about 276 KiB total. The running app does not fetch Google Fonts. Other scripts use the declared system fallback. Existing light-only surface, status, form, review-mark and chat colors now use semantic theme tokens. Imported HTML retains its isolated document styling. Garden’s light primary button is slightly darker than the reference to meet small-text contrast.

## Ownership

- `web/src/theme/`: preference store, controls, tokens, font declarations, layout variants and tests.
- `web/public/appearance-boot.js`, `web/index.html`: early startup restoration.
- `web/public/fonts/`: fonts, licenses and source notes.
- Existing App, WorkspaceShell, SettingsView and shared CSS: additive wiring and semantic token replacement.
- `web/vitest.config.ts`: allows raw token CSS in contrast checks.
- DESIGN.md and UX-CONTRACT.md: updated canonical ownership, layouts and behavior.

Claude retains backend/provider/agent workflow ownership. The current UI work is available in the working tree; it is not waiting on another API or source sync.

## Verification

**357 frontend tests across 79 files pass** (`npm --prefix web test -- --run --maxWorkers=4`); TypeScript/production build passes; strict UI audit has **zero findings**; git diff --check is clean. The theme coverage has 31 checks: 16 palette/mode contrast cases, nine early startup cases, four preference/keyboard/storage cases and two full-app draft-preservation cases. Text/status/link token pairs meet 4.5:1; focus rings and native field boundaries meet 3:1. Contrast tests consume the shipped token stylesheet.

One unrestricted-worker run exceeded the initial cost-history query deadline. The seven cost-history checks passed in isolation, followed by the full 357-test run at four workers. No test assertion was weakened.

The production main entry is 491.65 kB / 141.10 kB gzip, below Vite’s large-entry warning. Fonts are separate public assets, loaded as their faces are used. Port 5178 was restarted with isolated fake data and serves the boot script as JavaScript and fonts as font/woff2. Restart was needed because the previous dev server retained a stale public-file index.

**Outstanding validation:** screenshots and actual layout/keyboard checks at 320, 375, 414, 768, 1280 and 1440px. There is no callable browser connector; the installed BrowserAct daemon fails readiness, and the previously denied host-browser launch was not retried. Component and CSS-token checks do not establish rendered visual correctness. Device speech/autoplay verification remains outstanding from the earlier handoff.

## Review artifact

`.sync/codex-appearance-completion.patch` is the cumulative frontend/documentation change against effc1e7, including the previous model/voice, cost-history and recovery work plus new font assets. Its matching `.files.json` records the base commit and hashes. Forward application is checked against a disposable HEAD baseline and reverse application against this working tree. Older patches are historical and must not be applied over this newer cumulative artifact. No commit or push was made.
