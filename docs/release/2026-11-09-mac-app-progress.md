# Mac app build progress

Plan: docs/superpowers/plans/2026-11-09-personal-mac-app.md

Owner authorized execution after selecting the self-contained personal app. Isolated checkout based on HEAD; original conversation-audit edits are untouched. Independent pre-implementation review completed and corrections adopted.

- Baseline: 10 existing autostart/live-voice tests passed.
- Desktop contract: 13 tests passed after adding schema, isolated settings validation, .env path resolution, credential-safe errors, exclusive locks and parent monitoring.
- Decision: personal artifact minimum macOS 26 / arm64, matching installed MLX wheel; older macOS support is outside this artifact.
- Design reference service was unreachable; native additions use standard Apple controls and preserve the existing application interface.

Completed: native controller and unified Settings, packaging, Mac focus features,
independent preimplementation/final reviews and end-to-end acceptance. Final evidence is
in `2026-11-09-mac-app-evidence.md`.

Final corrections include per-attempt readiness, coordinated shutdown, reusable sockets,
trusted blob downloads, pending-focus cancellation, current-foreground rechecking and a
private short-path copy of eSpeak dictionaries. The latter fixes an actual dependency
buffer limit exposed by the long final bundle path. The original project remains intact.
