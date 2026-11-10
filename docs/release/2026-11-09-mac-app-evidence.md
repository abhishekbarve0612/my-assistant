# Personal Mac app delivery — 9 November 2026

Delivered in the attached isolated working copy under `dist/macos/2026-11-09/`:

- `Personal Assistant.app`: self-contained Apple Silicon / macOS 26+ application, about 1.5 GB.
- `Personal-Assistant-arm64.zip`: installation archive, about 431 MiB.
- `SHA256SUMS.txt`: archive checksum.

This is a personal, locally ad-hoc signed build, not a notarized public release. It uses
the committed application baseline `5e347c4`; unfinished conversation-audit edits in the
original checkout were preserved and are not bundled. No existing `.env`, personal data,
original checkout files, login-agent configuration or installed application was replaced.

## Behavior

Native window with existing interface; one Settings sidebar for assistant preferences
and Mac/runtime configuration; Keychain credentials; automatic managed speech; explicit
login startup; menu bar service controls; file inputs/downloads; and child-group cleanup.
API readiness is instance-verified before opening a page. Closing a window retains the
controller; Quit stops owned services. A port conflict reports the other installation.

Mac focus includes task-linked and timer-only sessions, Reminder/Guard modes, chosen work
apps, stable emergency exceptions, menu bar timer, optional nonactivating floating strip,
opt-in native notifications, breaks and Emergency stop. Task completion and elapsed time
are separate. Polling failures and backend changes suspend Guard; sessions never resume
silently at login. This is app-level foreground redirection, not tamper-proof OS blocking.

## Executed checks

- Final Python suite: **1,429 passed, 2 skipped** (208.89 seconds). Local-network fixtures
  ran with temporary test-server access; no real provider keys or paid evaluations.
- Web suite: **154 files / 756 tests passed**, with Node 26's experimental global Web
  Storage disabled for the existing jsdom setup. Default Node storage caused the first
  run to fail; the corrected test environment passed. No web implementation was changed.
- Web TypeScript/production build passed. Existing 500 kB bundle-size warning remains.
- Native core executable passed configuration/secret separation, failed-save recovery,
  instance lock, local-origin/blob policy, coordinated shutdown, focus task-versus-timer,
  idle/sleep, inactive-task, break and emergency-exit checks.
- Actual native-controller regression against a disposable task server passed pending
  start cancellation after Emergency stop, task polling, break and observed completion.
  The emergency-start race was reproduced before its fix.
- Final app compiled; **478 nested native components plus the app** were signed and
  `codesign --verify --deep --strict` passed.
- Clean-environment packaged smoke from the deep final folder passed API/static-page
  readiness, immediate restart with a keep-alive connection, abrupt parent-death cleanup,
  bundled English tokenization/model loading and **real Kokoro speech synthesis**.
- The first deep-path voice run exposed eSpeak's 160-byte native path buffer. A private,
  physical temporary dictionary copy fixes it; its short path/content/cleanup test and
  the final bundle's real synthesis passed. No installed speech source was modified.
- All changed Python files pass Ruff; `git diff --check` passes. Whole-repository Ruff
  still reports **60 pre-existing findings in 12 unchanged files**: debrief, DSA,
  interview, job-preparation, lab and Telegram modules/tests. They were not auto-fixed.
- Archive content and desktop source hashes were checked. No `.env`, owner database,
  client-secret file, executable editable path or external runtime symlink was shipped.

## Native UI observations and limits

Observed the packaged app's existing onboarding interface, native settings sidebar,
successful **Settings saved and assistant restarted**, focus configuration and a running
Reminder interval with break/emergency controls. The Mac locked during the remaining
visual checks; the disposable instance was stopped and its child cleanup verified.

Notification permission/delivery, microphone capture, login-item registration after a
real login and Guard-driven activation of other apps remain owner-controlled acceptance
checks. Guard policy/state transitions are tested, but actual cross-app enforcement was
not enabled over the owner's applications during verification. No privilege, Accessibility
or Screen Recording access was requested. Multidisplay/full-screen combinations were not
exhaustively certified. Existing provider/teaching quality limits in prior release notes
still apply; packaging is not evidence of live model quality.

Use [Mac app setup](../operations/mac-app.md) to import existing settings/data deliberately,
enable speech/login/notifications and understand focus behavior and recovery.
