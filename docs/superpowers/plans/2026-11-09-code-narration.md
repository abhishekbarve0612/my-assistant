# Code narration implementation plan

**Goal:** Speak an example-specific explanation instead of code, keeping its hidden
annotation and the original code intact in saved replies. Temporary code editing is
owned by the parallel code-box work and adds no message persistence API.

**Architecture:** A shared Markdown parser hides reserved inert comments, associates
a validated adjacent summary with one code block, and shares code recovery/ranges
between display and speech. Streaming consumes each annotation/code group atomically.
Legacy examples use only the neutral statement that code is shown on screen.

**Contract:** Immediately before each fenced code block, emit a single-line comment:
`<!-- assistant-code-speech: {"summary":"One or two spoken sentences about this example."} -->`.
The summary is plain text, at most 600 characters. Code remains fenced, not hidden.
Malformed, unattached, or incomplete records provide no summary and are never spoken.
Literal annotation syntax inside code stays code. No model calls or stored reply edits.

## Tasks

- [ ] Add RED parser/speech tests for two distinct code explanations in order, hidden
  malformed metadata, literal marker text inside code, exact recovered Java indentation,
  legacy noninvented fallback, and streaming comments/fences split across updates.
- [ ] Implement `replyTokens` and shared source ranges in
  `web/src/features/conversation/replyMarkdown.ts`; coordinate display integration
  with the code-box owner. Replace code speech in `speechText.ts` and
  `features/voice/speakAsWritten.ts` without changing source-offset ownership.
- [ ] Add generation guidance to the existing base/spoken-rich prompts so future code
  receives a short grounded spoken explanation before its fence, never code recitation.
- [ ] Run focused tests RED → GREEN, full web suite/typecheck and applicable prompt
  tests. Report limits; do not install or rebuild the app.
