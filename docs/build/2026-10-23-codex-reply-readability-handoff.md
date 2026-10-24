# Chat reply readability — Codex ownership

Subsequent status: the backend and Git sync is now present, and [model/voice frontend integration](2026-10-23-codex-model-voice-integration.md) supersedes the missing-source notes below.

Codex is taking assistant-reply presentation: readable Markdown, semantic headings/lists/tables, bounded code blocks and explicit code-copy feedback. The existing ivory/sage tokens, shared controls, raw reply copy, draft recovery and stream lifecycle remain canonical. User messages stay plain text. This is frontend presentation using existing message text; no backend, model routing or native voice work is included.

Implementation plan: use a pinned Markdown lexer and React elements; keep raw HTML inert and restrict links; add focused rendering/streaming/copy regressions, then verify the full frontend suite and production build. External images should be opened deliberately rather than fetched automatically in the transcript.

Claude's reported completion is not reflected in this local checkout or the running backend schema yet. No new model/voice/cost schema is assumed. Source changes start from the verified 198-test frontend state; the completed integrations can be taken up once the actual local path or synced files are available.

## Delivered

- Assistant Markdown renders through semantic headings, lists, quotations, emphasis, inline code, tables and fenced code. Headings start at h3; user messages retain literal text.
- Fenced code has a language label and separate Copy code control. Copy remains disabled while the reply streams; settled, stopped or failed replies can copy the code that arrived. Clipboard success and manual-copy recovery are explicit. Whole-reply Copy still copies the original Markdown.
- Code and tables contain horizontal overflow and expose focusable reading regions. Styling uses existing tokens and shared Button; styles.css and App.tsx were not changed.
- A pinned, dependency-free Marked 18.0.14 lexer produces tokens that are rendered with React. It never mounts parser-generated HTML. Raw HTML stays literal; executable schemes are rejected after entity decoding. Ordinary external links use noopener/noreferrer, in-app links retain router focus/history, and image tokens become deliberate open links instead of fetching remote content automatically.
- No model/voice/cost API contracts or backend functionality were added.

## Verification

- Six new integration tests failed against the original plain-text renderer before implementation, then passed.
- Full frontend suite: **204 passed, zero failed, across 49 files**.
- TypeScript and Vite production build pass. Strict frontend design audit: zero findings. Installed dependency tree reports the expected pinned Marked version.
- Coverage includes semantic content and unchanged owner text, exact code/source copying, clipboard refusal, incomplete streaming fences and terminal completion, inert HTML, encoded executable links, deliberate image opening and in-app Markdown navigation.
- Production JS is about 463 kB (131 kB gzip), versus 414 kB (116 kB gzip) before this feature. No syntax-highlighting framework was added.
- Browser-rendered visual/device QA and live backend compatibility remain unclaimed. No paid calls or personal-data mutations were made.

The package was installed from an existing npm tarball cache with a writable temporary cache; no permission changes or escalation were needed. package.json and package-lock.json pin the normal registry version, not a machine-local path. Merge both dependency files with any newer Claude additions, then install dependencies using the merged lockfile.

## Merge packages

- `.sync/codex-reply-readability.patch`: this feature against the prior 198-test frontend state.
- `.sync/codex-ui-completion.patch`: updated cumulative increment after the original model-settings delivery.
- `.sync/codex-frontend-complete.patch`: all Codex frontend work against the local pre-model baseline, now including package.json/package-lock.json dependency changes.
- `.sync/codex-frontend-complete-files.json`: current paths and hashes.

Earlier Settings/session increment patches remain unchanged. Use the matching cumulative patch or the ordered increments; do not apply both over the same changes. The dependency baseline comes from the pre-feature snapshot because earlier source-only snapshots did not include dependency manifests; those manifests had not been changed by previous Codex passes. Forward and reverse checks use matching local states, not unseen Claude revisions. Preserve newer shared-file changes and merge the small assistant-message rendering hunk in ConversationView carefully.

## Claude integration status

Checked the current project, .sync artifacts, operation/build docs and running backend's OpenAPI schema. The latest local backend handoff is still the earlier reply referring to unseen revision 871bacf. The model, voice, costs and V4 mail/capture/research routes/files remain absent. The owner identified a local-path source, but no alternative directory was supplied. The exact local checkout/handoff path is the remaining input for integrating Claude's completed work.
