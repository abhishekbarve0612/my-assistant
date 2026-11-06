# Responsive read-aloud

Date: 2026-11-06
Status: approved by the owner on 2026-11-06; implemented in this checkout.

## Intent and agreed scope

The owner requested all four improvements: temporary audio reuse, pause/resume, playback speed controls, and automatic speech while new replies are still being written. The goal is to reduce time to first speech and avoid synthesizing the same content repeatedly.

## Approach

Use an ordered queue of short, independently playable audio clips through the existing speech API. Reuse and improve the live-voice sentence/paragraph boundary handling. Prepare one clip ahead while the current clip plays, with at most one synthesis request in flight per player. Do not wait for a complete answer or a large paragraph before requesting the first complete sentence.

Alternative considered: native MLX byte streaming. It can reduce latency further, but requires server-version and audio-container compatibility work. Short-clip queueing is the selected initial approach, based on the owner's acceptance of the recommendation.

## Playback behavior

- Existing enabled/automatic-reading preferences govern automatic reading. When automatic reading is enabled, new assistant replies start speaking as soon as their first complete speakable sentence is synthesized. Earlier history does not start reading on load.
- Prefer a first complete sentence for the initial clip. Subsequent clips may group short sentences, preserving sentence/paragraph boundaries and bounded request sizes. Do not split at every period blindly; handle numbers, list markers and common abbreviations.
- Flush remaining prose when generation finishes. Skip fenced code, markup and citation artifacts consistently with existing read-aloud.
- Queue clips in text order without duplicates when streamed text updates. Cancel obsolete work on a new turn, thread switch, stop, voice disable, or loss of active visibility, preserving existing lifecycle rules.
- Pause retains the current position and queued clips. Resume continues from that position without regenerating completed clips. Pause may finish the current in-flight synthesis but does not grow an unbounded queue.
- Stop ends playback; replay starts from the beginning using cached clips. Live voice retains its existing microphone and interruption behavior and never speaks simultaneously with ordinary read-aloud.
- Show preparing, playing, paused and waiting-for-next-audio states accurately. Browser autoplay rejection leaves an actionable manual playback control.

## Audio reuse and speed

Proposal defaults chosen by the implementer: cache completed local audio clips in browser memory for ten minutes since last use, bounded to 50 MiB with least-recently-used eviction. Do not evict a clip actively being played. Clear private audio on logout; refresh clears the in-memory cache. No disk persistence or cross-device reuse is required.

Cache identity includes exact speakable text, effective voice, speech model/server configuration identity, format and any synthesis-affecting options. A changed voice or text cannot reuse incompatible audio. Repeated requests for the same pending clip share work where cancellation ownership can be preserved safely. Failed or partial audio is never cached.

Generate local speech at a stable base speed and apply the selected 0.5–2× speed in the player with pitch preservation where supported. Speed changes apply immediately and to future clips without another synthesis request. Persist the existing speaking-speed preference without multiplying generation speed and playback speed. Browser speech fallback remains supported; its pause/rate limitations must be handled explicitly rather than promising cached browser audio.

## Constraints and non-goals

No new paid service, model replacement, automatic setting enablement for users who disabled reading, persistent audio archive, or native MLX stream transport in this change. First speech still requires a complete speakable fragment and its synthesis; uninterrupted playback cannot be guaranteed if generation is slower than listening.

## Verification

Verify that first speech begins before answer completion; later clips synthesize during playback; completion flushes trailing text exactly once; replay and pause/resume do not regenerate cached clips; speed changes affect playback without synthesis; cache expiry, eviction and identity changes behave correctly; cancellation prevents stale playback; code blocks and fragmented markdown remain excluded; autoplay errors and browser fallback remain usable. Exercise automatic reading with live voice and route changes to prevent overlapping players. Run relevant frontend tests, type checking and production build, plus backend checks if its contracts change. Report real-MLX latency separately from fake-audio mechanical checks.
