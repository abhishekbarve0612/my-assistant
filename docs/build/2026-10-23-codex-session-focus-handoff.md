# Session controls and microphone follow-up — Codex ownership

Codex owns the frontend session-focus recovery pass: failed aim/park saves must retain writing; unfinished session inputs should recover by thread; reads need visible retry and stale-result protection; mutations need duplicate-submit protection and completion feedback. Browser dictation must stop when a mounted conversation becomes hidden. This pass touches FocusPanel, ConversationView, WorkspaceView, conversation-experience.css, tests and design context. Backend workflows, model configuration mechanics, native voice and V4 mail/capture/research remain Anthropic's scope.

The earlier model-settings, completion and Settings-navigation handoffs still apply. This pass starts from the 188-test frontend state.

## Delivered behavior

- A failed aim or side-question save retains the input. Both drafts recover by thread after leaving the workspace or reloading; recovery never writes to the server automatically. Each unchanged draft retains its request ID across a deliberate retry and navigation.
- The session panel prevents concurrent submissions and locks its controls during mutation or refresh. Initial reads show loading; failures offer **Retry session controls** while chat remains usable. Superseded responses cannot replace newer session state. Confirmed saves and failed follow-up reads have separate feedback, so a refresh retry does not repeat the write.
- Completion status is visible as well as announced. Browser-storage failure warns the owner to save/copy unfinished session text before leaving.
- Workspace tabs now retain the selected thread and its reply connection. Previously the nullable route.threadId caused Material/Practice/etc. to remove the chat, and the Conversation link could return to a different, newer thread. WorkspaceView now retains the selection and mounts the conversation after its first visit. It still reports missing threads without substituting another.
- Hidden chat stops dictation and ignores trailing speech while the reply keeps streaming. Streaming scroll runs only while chat is active. Returning to Conversation resumes the same thread and draft.

## Verification

- Full frontend suite: **198 passed, zero failed, across 48 files**; ten new regression tests.
- Production build passes, including TypeScript. Final targeted run after correcting unsupported test-query options: ten passed.
- Strict frontend design audit: zero findings.
- Seven initial regression tests reproduced lost writing, missing recovery, duplicate submits, unmounting and wrong-thread return before the fixes. Two additional guard-removal checks verified that the stable-request and stale-response tests fail when their production protections are removed; both guards were restored before final verification.
- Existing focus, chat, model/settings and navigation coverage remains passing. Tests use the isolated fake API and recognition adapter; no personal records or paid calls were used.

Browser visual, live-provider and device-level microphone checks remain unclaimed. The local backend sync still lacks the newer model/voice implementation; no request/response schema was invented and no competing voice mechanics were added. The existing browser-dictation hook was unchanged.

## Merge packages

- `.sync/codex-session-focus.patch`: this pass only, based on the 188-test frontend state.
- `.sync/codex-settings-followup.patch`: previous 177-to-188 increment, unchanged by this pass. If merging from that 177-test state, apply it before codex-session-focus.patch.
- `.sync/codex-ui-completion.patch`: updated cumulative increment after the original model-settings delivery.
- `.sync/codex-frontend-complete.patch`: all Codex frontend changes against the local pre-model baseline.
- `.sync/codex-frontend-complete-files.json`: current paths and hashes.

Use the matching cumulative package or the ordered increments. Shared hunks in WorkspaceView and ConversationView need careful merging with newer Anthropic work. Global styles.css, App.tsx, backend source, provider adapters and native voice remain untouched by this pass. Patch checks use their matching local bases; a clean apply to unseen backend revision 871bacf is not claimed.
