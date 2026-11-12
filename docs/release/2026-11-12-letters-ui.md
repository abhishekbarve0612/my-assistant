# Letters UI implementation evidence

Implemented on main following owner approval of the local three-screen prototype.
Spec: ../superpowers/specs/2026-11-12-letters-design.md.

- Typed backend wrappers; every mutation disables transport auto-replay.
- Recoverable scratchpad/reply drafts, conditional checkpoints, stale-version choices,
  persisted uncertain-send identity and late-acknowledgement protection.
- Write navigation and native reading-Focus bridge; no speech controls.
- Inbox Letters band, pagination and independent unread count; visible-reply read markers.
- Letter detail, plain-text model rendering, care/demo states, readings, P.S. controls,
  signals, wrap/reopen, privacy, subject editing and confirmed deletion.
- Me directs writing to Write; reflection service and standalone recovery tests remain.

Review: independent reviewer identified checkpoint/send overlap, failed checkpoint
recovery, and read markers after a hidden window returns. Fixed all three. Added focused
regression checks for the first two; visibility handling reobserves rendered replies.

Free browser QA used an isolated backend on port 49328, disposable data under
/tmp/assistant-letters-qa, Settings(_env_file=None, provider_mode='demo'), and demo replies.
Observed: multiline typing and checkpoint, Focus/exit, successful send, persisted letter,
explicit demo reply, wrap/reopen and Inbox listing. No personal data or paid models used.

Final checks: all 162 web test files / 797 tests passed; TypeScript and production
build passed. Browser samples included 360 px Inbox in dark mode, with the normal
viewport restored afterwards. Existing Vite large-chunk warning remains.

Acceptance still pending: live reply quality (owner explicitly deferred paid checks),
actual packaged native Write Focus and Wispr input. Phone/dark Inbox sampling does not
certify every workflow on every theme.
The preview is not production state and its sample buttons do not prove backend behavior.
