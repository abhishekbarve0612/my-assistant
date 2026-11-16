# Letters step 3: voices, correspondents page, Mac shortcut, phone pass (2026-11-16)

Spec: docs/superpowers/specs/2026-11-12-letters-design.md, step 3.

## What changed

- **A voice per correspondent.** Migration 1490 adds `correspondents.voice`. A new correspondent gets
  the Kokoro voice used least among the active ones (bm_george, af_heart, am_michael, bf_emma,
  af_bella); existing ones were given voices round-robin. Each reply in a letter has a
  **Read aloud** button that speaks it in that voice through the local speech server, or the
  browser's own speech when the server isn't running. Care replies have no button.
- **Who writes to you** (`/letters/correspondents`, linked from the Inbox). Each correspondent with
  their style, what they notice, letter count, last letter, how their letters landed
  (helped / acted on / not that / too harsh / too soft), a voice picker with a "Hear it" preview,
  and a page per correspondent listing their letters.
  API: `GET /api/v1/letters/correspondents/{id}`, `PATCH /api/v1/letters/correspondents/{id}`
  with `{"voice": "bm_george" | null}`.
- **Mac shortcut.** Control-Option-W from anywhere opens the app on Write. Also in the menu bar
  menu as "Write a letter (⌃⌥W)". Built without a Mac here, so the Swift change is **not compiled
  or tried yet**: rebuild the app and press the shortcut once.
- **Phone pass.** On narrow screens the letter buttons are 44px tall, rows stack, and the
  correspondent cards and voice picker wrap.

## Still open

- Build the Mac app and try ⌃⌥W.
- The live 12-letter quality check (needs paid model keys).
