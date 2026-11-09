# Personal Mac app implementation plan

Spec: ../specs/2026-11-09-personal-mac-app-design.md

Execution: inline, authorized by the owner's “build it” instruction after selecting the personal app approach. Keep the unrelated dirty checkout intact. Independent review of this package precedes implementation; one fresh whole-change review follows verification.

## Task 1 — Desktop runtime contract

Add assistant.desktop with schema generation, validation, .env import, isolated process environment, stdin configuration, readiness token, exclusive data-directory ownership and parent-death monitoring. Tests first for rejecting unknown/unsafe settings, secret redaction, path resolution, real locking and parent cleanup. Reuse the ordinary API and worker. Expected: targeted desktop tests and existing lifecycle/voice tests pass.

## Task 2 — Native controller and Settings

Add macos Swift sources: native window/WebKit, menu bar, single-instance lock, Keychain/config persistence, typed schema-based configuration form alongside the existing settings view, start at login, startup progress and recovery, permission/navigation/download delegates and process supervision. Start with executable Swift behavioral tests for persistence/secret separation and origin policy; then compile and inspect the real UI. Expected: native tests and Swift compilation pass; text startup works even if voice fails.

## Task 3 — Reproducible app packaging

Add a Python builder that copies allowlisted application resources and licenses, embeds relocated standalone Python plus separately copied backend/speech packages, generates settings schema, compiles/signs native executable and makes a .app and ZIP. Add packaging tests for allowed resources, relative runtime links and relocation. Build the web client in the isolated checkout. Expected: built API works under a clean environment from a relocated path with spaces; speech imports include the installed English tokenizer/model; no source checkout/runtime paths or personal data are required.

## Task 4 — Acceptance and release evidence

Run Python suite, web typecheck/tests/build, native tests, packaged backend readiness, service shutdown, speech API/model readiness and native UI smoke checks. Inspect artifact and signatures. Independently review changes and resolve material findings. Update operator docs and release evidence with exact checks, limitations and artifact locations. Do not enable login startup, run paid models, modify original .env/data or replace an installed app during verification.

## Task 5 — Owner-requested Mac focus features

Add native Focus session model, menu bar timer, floating status panel, notification opt-in, task-list polling, allowed-work-app picker, Reminder/Guard modes, breaks and emergency exit. Write behavioral native tests for completion versus timer, dropped/missing task suspension, allowed/system application exceptions, idle/sleep time, and break/exit release. Independently review the expanded specification before implementation. Verify reminder-mode UI without enabling a guard over the owner's other apps, and test enforcement policy as a deterministic native unit. Focus work remains local, read-only toward the domain API, and permission requests remain owner actions. Recompile and package final app after these additions; earlier artifact is a smoke candidate only.

## Review focus

Credentials must not leak in validation/logging/preferences. Untrusted web content must not gain native permissions or access to credentials. Port conflicts must not cause attachment to another backend. Single-instance and parent-child cleanup must prevent duplicate workers and orphaned voice servers. Validate every editable field before persistence; selected data directories and imported paths must retain clear ownership. Bundled runtimes must relocate without relying on checkout, virtualenv symlinks or tool installations. Do not overclaim microphone, login, update/signing or live voice coverage.
