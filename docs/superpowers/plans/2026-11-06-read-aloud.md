# Responsive Read-aloud Implementation Plan

Spec: ../specs/2026-11-06-read-aloud-design.md (approved by owner).
Execution: inline in the current detached checkout, preserving unrelated files. Owner explicitly authorized starting implementation; no further planning approval is needed.

1. Add bounded in-memory clip caching and a queue player in web/src/features/voice/. Cover replay, expiry/eviction, pending work, cancellation, pause, speed, ordering and synthesis concurrency with deterministic tests. Use stable synthesis identity from backend voice status. Generate at speed 1 and apply playback rate separately.
2. Improve speakAsWritten.ts first-sentence segmentation and safe bounded pieces. Test unfinished markdown, numbers, abbreviations, final remainder and punctuation-free text.
3. Connect useReplySpeech and ConversationView to incremental new-reply updates, preserving old-history and live-voice lifecycle rules. Add pause/resume and speed controls with existing UI primitives; persist speed. Test streaming before completion, replay, toolbar controls, hiding and stop suppression.
4. Reuse clip cache and serialization in live voice without changing microphone/interrupt semantics. Add regression coverage and document browser fallback limitations.
5. Run focused tests, frontend suite, typecheck/build and relevant backend tests. Inspect rendered controls where tooling permits, review changes, and record evidence and remaining live-MLX latency checks.

Review focus: rejected autoplay and late fetch completion; stopping while streamed text keeps arriving; final text revisions; cache config identity and logout; pause during an in-flight request; duplicate speech across live/ordinary modes.
