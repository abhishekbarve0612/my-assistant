# Live voice mode and spoken interviews — 26 October 2026

Voice phase 2: a hands-free conversation like ChatGPT's voice mode, built on the local
Whisper and Kokoro server from phase 1. Nothing paid, and no audio leaves the Mac.

## What it does

- A waveform button next to the microphone in every chat starts **live voice**. The message
  box is replaced by a live panel; the conversation stays on screen as usual.
- It listens and notices when you start talking. Your words appear while you speak (a
  transcription of the audio so far, about every two seconds).
- When you pause (1.4 s by default, at least 2.2 s in interviews), the clip is transcribed
  and sent as your turn. "Send now" sends without waiting for the pause.
- The reply is spoken **sentence by sentence while it is still being written**, then it goes
  straight back to listening.
- Speaking over a reply interrupts it: the reply stops (what it said so far is kept) and it
  listens. "Interrupt" does the same by tap. Turn voice interrupting off in Settings if
  speakers make it interrupt itself.
- It turns itself off after 35 s of quiet while listening (90 s in interviews), with a
  countdown for the last 10 s. "Stop listening" or End also ends it, and so does the app going
  to the background.
- The assistant knows a turn was spoken (`spoken: true`), so it answers briefly and
  conversationally, without lists, tables or code dumps, and reads misheard technical terms
  for what you meant.

## Spoken interviews

- Live voice in an interview reads each question aloud ("Question 2. …") when it reaches it.
- Spoken controls: "next question", "a hint" (recorded, then the interviewer gives it),
  "pause" (pauses the clock and ends live voice), "repeat the question", "say that again".
- The interviewer gets its own spoken guidance: phone-interview turns, code goes through the
  editor link, filler isn't remarked on.
- Feedback is told which answers were spoken, so transcription slips, punctuation and filler
  aren't scored; it judges the substance and how clearly it was explained aloud.

## Changes

- Backend: migration 1110 (`turns.spoken`; `voice_settings` live columns),
  `StartTurn.spoken`, `TurnHandle.spoken` adds the spoken block in the volatile layer (the
  cached stable prefix is unchanged), prompts `spoken.md` and `spoken_interviewer.md`, live
  settings on `PUT /settings/voice` with bounds, an optional vocabulary `prompt` on
  `/voice/transcribe`, interview feedback's spoken note.
- Web: `web/src/features/voice/` — `segmenter.ts` (speech start/end from loudness against a
  learned noise floor, 400 ms pre-roll, WAV encoding), `microphone.ts` (16 kHz frames with echo
  cancellation), `speakAsWritten.ts` (next finished sentence of a streaming reply, holds open
  code blocks; spoken commands), `useLiveVoice.ts` (the loop), `LivePanel.tsx`. Wired into
  `ConversationView` (a `live` prop for pages) and the interview `SessionView`. Settings >
  Voice has a Live voice section.
- I built the UI myself rather than handing it to Codex, because the timing is the hard part.

## Checks

- Backend: 979 passed before the docs pass (new: `tests/test_live_voice.py`, a spoken-feedback
  test). Ruff is clean on changed files.
- Web: 596 tests passed, `tsc` clean, `vite build` ok. New: segmenter, sentence pieces and
  commands, the live loop (send on pause, streamed speech, listen again, "stop listening",
  idle off, short clicks ignored, interrupt by voice and by tap, refused microphone), the
  interview (question read aloud, "next question", "pause"), and live settings.
- Real Chromium with a fake microphone playing a recorded clip, against the demo API: the full
  loop ran (listening 0.1 s, hearing 1.7 s, thinking 4.7 s, speaking 5.0 s while the reply was
  still streaming, listening again 6.3 s), with one live preview and one final transcription.

## Not tried yet (needs you)

- With your real mlx-audio server and microphone: how quickly Whisper turns a clip around on
  the M3, whether 1.4 s feels right, and whether replies on the MacBook speakers trigger
  interrupts (echo cancellation should stop most of it).
- On the phone over Tailscale (iPhone Safari unlocks audio from the Start tap; the screen
  locking ends live voice).
- A live model's spoken replies and spoken interview feedback (demo mode only so far).
