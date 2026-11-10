# Independent Mac app implementation reviews

Two independent reviewers covered the architecture before implementation and the finished
implementation. The focus addition received its own preimplementation and implementation
review after the owner's expanded request.

Required original findings were corrected: readiness before the SPA catch-all, reusable
socket binding without accepting another active listener, shared awaited shutdown for
overlapping restarts, per-attempt readiness identity, and trusted local blob downloads.
Native tests cover overlapping shutdown and download-origin decisions; a real packaged
backend smoke covers token readiness and immediate restart with a keep-alive connection.

The focus review required cancellation of pending startup after Emergency stop and current
foreground policy evaluation on start/resume/wake. The actual native-controller regression
reproduced the queued-start failure before correction and passed afterward. Reminder
nudges are visible in the strip/menu bar when notifications are off. The app-opening
button accurately says Open Assistant; it does not claim a task-specific deep link.

Other adopted safeguards: unfiltered task monitoring, immutable IDs and generation checks,
fail-open task/server failures, separate task/time completion, stable system-app exceptions,
idle/sleep accounting, generic notification text, and no automatic guard restoration.

Remaining acceptance boundaries: actual system notification permission, login startup,
microphone capture permission and Guard-driven app activation are owner-controlled and
not exercised by automated policy tests. The actual Guard mode is an application-level
return-to-task aid, not an OS security restriction. Developer ID/notarization and support
for older Macs remain outside this personal artifact.
