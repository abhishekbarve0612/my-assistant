# Letters UI Implementation Plan

> Execute inline with superpowers:executing-plans; owner authorized main directly and approved mockups.

Goal: connect the approved Write/Inbox/letter design to the merged Letters backend.
Spec: docs/superpowers/specs/2026-11-12-letters-design.md and docs/build/2026-11-12-codex-letters-ui.md.

Architecture: typed transport wrappers; shared recoverable composer; separate Inbox band and letter detail; existing shell, theme, controls and native focus bridge.

Constraints: no paid checks; no speech controls; no Sleep on it controls in step 1; preserve all existing Inbox areas. Mockup approval permits UI work, while live quality acceptance remains pending.

Review focus: stale draft writes; lost-send receipt across refresh; late acknowledgement/newer typing; unread replies arriving during display; unsupported proposal kinds must have no executable controls.

Tasks:
- [x] Typed Letters API and fixture-backed tests; writes disable transport replay.
- [x] Draft composer with local persistence, conditional server saves, conflict resolution, sealed send receipt and explicit retry.
- [x] Write route and shell/native Focus integration without remounting composer.
- [x] Inbox band, pagination, independent unread refresh.
- [x] Letter detail, replies, proposals, signals, lifecycle controls and deletion through shared dialog conventions.
- [x] Replace Me reflection entry with Write link; preserve backend reflections.
- [ ] Typecheck, focused tests, build, browser samples, native Focus check, independent final review.

Implementation is not release acceptance: real-model qualitative evaluation remains explicitly deferred at owner's request.

Execution: browser flow and 797 web tests passed. Independent review findings fixed.
Ruling: owner requested free checks, so live qualitative acceptance stays deferred.
Native bridge tested as a component; actual packaged Write Focus and Wispr remain unverified.
