# Settings and chat follow-up — Codex ownership

Codex is continuing the frontend work while Anthropic is paused. This follow-up owns the paused-chat route into the relevant Settings section, keyboard focus for section links, composer input accessibility/composition handling, and source-folder form recovery. Shared touches are limited to the router, workspace shell, conversation UI/hook and Settings UI; backend routes, native voice transport, model workflows, and V4 mail/capture/research remain Anthropic's scope.

The model and voice backend revision is still absent locally. This work uses existing error codes and source-folder routes and does not assume new API response shapes.

Subsequent update: [Session controls and tab continuity](2026-10-23-codex-session-focus-handoff.md). The current cumulative patch includes that pass too; the 188-test total below records this delivery state.

## Delivered behavior

- Model-not-configured replies offer **Choose a model**. Provider/unpriced failures offer **Review models**. Budget refusals offer **Review spending**. These open the actual Settings section and focus its heading, retaining the question without resending it.
- Settings links support direct bookmarks, initial app load, same-page changes and Back. Removing the section fragment through the Settings navigation returns focus and scroll to main. Broken fragment encoding is ignored without breaking the page. Headings use tabIndex=-1 so normal Tab navigation stays on controls.
- The composer avoids sending on IME-confirming Enter, including WebKit's keyCode 229 path, and associates its help/length error with the message input. Oversized text stays editable; the send control remains disabled.
- Source-folder load retry clears the previous error. Mutations lock path and kind until they settle, then announce the confirmed result. A failed addition retains both entered values; removal explicitly describes stopping reads while leaving source files alone.

## Verification and limits

The nine initial regressions failed for the intended missing behavior before implementation. A further navigation test exposed the same-page fragment-reset focus/scroll gap, which was then fixed. The full frontend suite passes **188/188 tests across 46 files**, with eleven additional tests since the previous completion pass. TypeScript and the Vite production build pass. The strict frontend design audit has zero findings. The preview at http://127.0.0.1:5178/settings responds successfully.

Browser-rendered visual QA and device-level IME/microphone verification remain unclaimed because of the browser sandbox/tool limitations recorded in the earlier completion handoff. Backend sources, native voice, V4 mail/capture/research and detailed usage-cost schemas remain Anthropic's scope. Live model response compatibility still awaits the backend sync.

## Merge packages

- `.sync/codex-settings-followup.patch`: only this pass, based on the previously delivered 177-test frontend state.
- `.sync/codex-ui-completion.patch`: updated increment from the original model-settings delivery, including both subsequent UI passes.
- `.sync/codex-frontend-complete.patch`: updated cumulative patch from the local pre-model baseline.
- `.sync/codex-frontend-complete-files.json`: current changed-file list and content hashes.

Apply exactly one matching patch. The checkout has no .git directory; these are patches against documented local states, not commits or a verified clean merge against the unseen revision 871bacf. Preserve Anthropic's V4 changes in shared Settings/API/styles files and merge the hunks carefully. Global styles.css and App.tsx remain untouched. The backend-assignment scope and ownership acknowledgment remain in the earlier handoffs.
