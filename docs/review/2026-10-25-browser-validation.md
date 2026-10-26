# Browser validation — 25 October 2026

The isolated Vite fake-API preview now starts on127.0.0.1:5183. This supersedes the earlier listener-permission blocker. Checks used the ChatGPT in-app browser against demo data, without live provider calls or owner-record mutations. Preview stylesheet changes required restarting Vite and reloading before verification; stale pre-restart captures were not used to establish the fix.

## Implemented during this continuation

- Practice attempt history initially shows20 returned records, with local question/answer filtering, explicit loaded counts and Show more. Filtering makes no additional history requests. Previously exposed attempt cards stay mounted while hidden, retaining open revision editors and in-progress controls. This does not implement server pagination.
- Settings can collapse/expand all four groups in one action. Children stay mounted. Selecting a section shortcut reopens its group. Browser checks confirmed a retained unsaved name and no save on collapse.
- The narrow Garden rail broke Appearance and Garden into fragments at768px. The shortcut now uses a two-row grid with a shared swatch; the refreshed browser screenshot confirms intact labels.

## Browser evidence

| Check | Result and limits |
| --- | --- |
| Appearance dialog, eight presets × Light/Dark,320×740 | All16 states fit the viewport: dialog288px wide and708px high; document320px wide. This verifies geometry, not a complete contrast/accessibility audit. |
| Draft retention, eight presets,1280×900 | Unsent synthetic draft retained through every change; Escape closed Appearance and returned focus to its trigger each time. No draft sent. |
| Today, Inbox, Learning activities and Project practice at320/375/414/768 widths | Document and main scroll widths matched available widths after heading/control readiness. Project practice exercised explicit missing-demo-route errors; no populated project session/start claim. |
| DSA, Interview and Me at320/414/768 widths | No horizontal document/main overflow in inspected entry states. No session started. |
| Settings,375px | Collapse hides input; section link reopens correct group with the same unsaved value. Screenshot records compact groups. |
| Learning overview,375px | Explicit workspace selection exposes canonical activity links without starting an activity. |
| Captured console errors during responsive sweep | None returned by the browser error-log query. Not a comprehensive network/performance audit. |

Native modal Tab/Shift+Tab traversal was sampled. Browser chrome can receive focus in the native sequence; no claim of a custom focus trap or full assistive-technology validation is made. No microphone, camera, notification or third-party account permission was requested.

## Saved captures

- screenshots/2026-10-25/desktop-garden-draft.png
- screenshots/2026-10-25/phone-learning-garden.png
- screenshots/2026-10-25/phone-settings-collapsed.png

Still open: physical phone virtual keyboard/audio, screen reader and200% zoom, reduced motion, populated long-content/editor/project interactions and a full rendered preset matrix for every application screen. The browser used demo records; it does not establish live backend integration.

## Follow-up mobile Settings check

The phone section shortcut wall was replaced with a native picker, verified at375px in the in-app browser. Selecting Editors reopened Learning and focused its heading at69px below the viewport top (clear of the56px top bar). The compact page capture is screenshots/2026-10-25/phone-settings-picker.png. Desktop keeps its original shortcut links. Readiness disclosure/retry has automated coverage; no populated real-device readiness validation is claimed.

## DSA lifecycle follow-through

Using an isolated fake API on127.0.0.1:5184, opened problem485, selected Real interview, started practice, typed an unsent question, confirmed Switch to tutoring, and verified the same question remained editable at tutor step1. Clicking Skip moved to step2 only. No message was sent. Screenshot: screenshots/2026-10-25/dsa-tutoring-after-switch.png. This test found and reproduced the StrictMode aborted-initial-read hang; the corrected hook passed a dedicated StrictMode test and the browser flow. It verifies demo rendered behavior, not live grading/provider or real-device timing.

## Editor pairing generator regression

The existing backend on 127.0.0.1:8000 returned 404 for GET /api/v1/ide/devices and advertised no IDE routes in OpenAPI, despite those routes being registered in the current source. The frontend hid its entire pairing form when that read failed. The form now stays visible, its action says Generate pairing code, and a missing route explains that the backend needs restarting. Pairing appears directly in Editors; sharing preferences remain in a separate disclosure.

Against a fresh real backend on 127.0.0.1:8185 with disposable data, clicked Generate pairing code and observed a generated code, ten-minute expiry, copy control, and editor command instructions. Screenshot: screenshots/2026-10-25/editor-pairing-generator.png. No real owner device was paired. Seven settings tests, all 21 IDE backend tests, and the production build passed. Backend tests ran from /tmp to avoid importing owner-specific .env configuration; frontend tests used NODE_OPTIONS=--no-experimental-webstorage for Node 26/jsdom compatibility.

The existing owner backend could not be restarted: the operating system denied sending its process a graceful termination signal. Its pairing API therefore remains unavailable until that process is restarted. This capture verifies the current frontend and backend together, not the stale owner process. The reported vertical scrolling and overlapping controls remain open.

## Local UI continuation after the cloud-session interruption

Recovered the earlier session's saved layout fixes and verified the current running UI on the Mac. The earlier restart limitation above is historical; the prior session subsequently reported the pairing API available. This continuation made no backend restart or pairing change.

The active DSA path still reproduced the reported phone failure: at 375×740 its controls left a 32px message log and pushed the composer below the viewport. Ordinary-chat fixes had not covered this separate wrapper. Practice/editor tools now enter the canonical ConversationView through a sessionTools slot, sharing its flex layout with the message log and composer. Their native disclosure starts collapsed below 760px, retains mounted note/editor state, and scrolls within a bounded area when expanded. Progress and the single canonical countdown remain visible in its summary. A shorter 320×640 check caught that merely bounding the outer wrapper was insufficient; the shared slot fixes that case as well. The composer remains within the viewport with tools expanded, although the message log can be small at this short height.

Also corrected shrinking horizontal thread items (two visible title lines, full accessible/title text), added 12px vertical rhythm to codebase introductions and project task cards/steps, separated material search fields/actions/status, and reused hideWhenEmpty for Today's project discovery. Existing active-task and failure/retry states remain available.

Verification uses the real app at 127.0.0.1:5173 for read-only populated catalogue, Today, workspace, Library, Practice, Workshops, Me, Interview and DSA-entry inspection; 127.0.0.1:5184 uses disposable in-memory fake data for starting tutoring and editing unsent notes/messages. The fake API still lacks project catalogue routes, so project visuals were checked through real read-only data. No original codebase, owner note, task state, provider or account mutation was needed.

Automated regressions cover collapsed phone tools retaining both textarea identity and writing, and the interview clock remaining visible while tools are collapsed. A fresh source-only independent review found no material regressions. The static premium audit returned zero findings. Final verification: **560 frontend tests across 128 files passed; TypeScript/production build passed; git diff --check clean.**

Final DSA browser matrix at 375×740 checked all eight presets with tools both collapsed and expanded: 16 states, no horizontal main overflow, composer bottom at 740px (739px for Grid), and the unsent message retained. With the multiline synthetic draft, the collapsed message log measured 193–212px. Expanded tools yield space to the composer. Short-phone 320×640 and desktop 1280×900 checks also kept the composer in bounds. The desktop check retained the unsaved working notes after theme/viewport changes. Captured browser warning/error logs were empty. Temporary captures are `/tmp/assistant-dsa-phone-after.png` and `/tmp/assistant-project-steps-phone.png`; they are not committed artifacts. The fake preview was restored to Desk/System and its normal viewport.

Physical keyboard/audio, screen readers, actual browser zoom, and exhaustive populated flows across all presets remain outside this evidence.

## Library writing, reading and expanded forms continuation

Reproduced that New note left focus on its sidebar button and the phone writing area below the viewport when guide/folder forms were expanded. Explicit New note, Edit, Write my note on this and Resume draft now focus the title and bring the editor into view. Cancel restores a connected opening control, or the reloaded note heading after an edit. Automatic draft restoration retains its existing behavior without requesting keyboard focus.

Opening a saved note now focuses and reveals its heading rather than leaving the phone at the top of the search/sidebar tools. Missing-version and error states use the same reading boundary. A regression caught focus falling to the document body when Open current version removed its own button; recovery now focuses the available note heading. Valid version changes keep focus in the version picker, and ordinary refreshes do not repeat the focus transition. Stored HTML remains sandboxed and exact revision URLs are unchanged.

Guide options now have 44px minimum label rows; the multiline no-rush label measured 64px at 320px. Material textareas have a 120px minimum and internal scrolling, and note editors retain their large writing area without a manual resize handle. The browser caught an initial CSS specificity conflict; the final computed resize value is none.

Browser coverage used disposable data on 127.0.0.1:5184: phone 375×740 and 320×740, plus Studio desktop 1280×900. Exercised new note → save → select note → edit → cancel; new note → type → cancel → resume; expanded guide/folder forms; and manual workshop creation through its active submission form. The recovered note text remained intact. At 320px the title focused at 104px below the viewport top, main horizontal overflow was zero, document scroll remained zero, and root height matched the viewport. Captured warning/error logs were empty. Temporary editor evidence: `/tmp/assistant-library-phone-final.png`.

The synthetic saved note's iframe view request is outside the fake fetch adapter and returned the real server's not-found response. This pass verifies reading navigation, controls and layout; it does not claim successful delivery of that synthetic stored document. No live owner record or original application data was modified. Physical keyboard/audio, screen reader and actual browser zoom remain unverified.

Final verification: **562 frontend tests across 128 files passed**, followed by all 22 Library regressions after the final focus assertions; TypeScript/production build passed after the last CSS fix; strict static audit found zero findings; git diff --check was clean. A fresh source-only independent review found no material regressions.

## 26 October — regular interviews and Practice history

Reproduced the regular-interview phone layout: at 375×740 the composer bottom was 884px, below the screen. DSA's earlier fix did not cover this separate route. Live interviews now fill their available pane, keep the canonical timer and question visible, and put actions/editor controls into the existing shared conversation-tools slot. The empty transcript asks for an answer rather than offering a generic subject chat. Long questions have a focusable scroll area. Studio's 1280×900 masthead left a 673px pane: the pane now starts with folded tools, giving the message log 173px instead of 48px. Manual expansion remains available.

The first implementation moved practice feedback between live and completed slots. A new regression reproduced that remount; the corrected subtree keeps the same feedback component and reads final feedback when live changes. Another regression reproduced composer remount on a tutoring switch. The key now follows thread identity, and an actual server role change updates the existing next-reply role. These tests cover the same composer/draft across switching, the same feedback boundary across ending, and an immediate final-feedback read. Real-interview assessment remains gated until the interview ends.

Question entry had no focus transition or success message. It now reveals/focuses the Question field, preserves text across Close, confirms the returned approval state and prepares for another entry after success. Related fields lock during saving. Native gray question-state buttons now use the canonical segmented colors, dimensions and pressed styling. The populated Practice history exposed another offscreen form: Improve this answer now reveals/focuses its textarea, Cancel returns to its opening button, and reopening keeps its draft. Both form paths share useRevealedFormFocus; initially restored forms do not steal focus. A previously timing-sensitive DSA regression now waits for its deferred panel before querying My notes.

Browser evidence uses disposable in-memory data at 127.0.0.1:5184, with no paid calls or owner-record writes. Started a regular interview, typed an unsent answer, expanded/collapsed tools, paused/resumed, then confirmed a tutoring switch and observed the same input ID/text with the clock removed. At 375×740, all eight presets passed collapsed/expanded geometry checks with no horizontal main overflow and the composer bottom at 724px. At 320×640 the composer stayed at 624px. Studio desktop retained an in-bounds composer; PageDown scrolled the long current question inside its own boundary. A synthetic manual question was saved with confirmation, and a long code-containing practice attempt was saved and revised. The improved-answer field focused at 291px on the phone, retained the appended revision after Cancel/reopen, and computed resize was none. Captured warning/error logs were empty.

Temporary captures: `/tmp/assistant-interview-phone-after.png`, `/tmp/assistant-question-filters-phone.png`, `/tmp/assistant-practice-revision-phone.png`. These checks do not establish physical-keyboard/audio behavior, assistive-technology compatibility, real model grading, or exhaustive history pagination. Independent source review found no further material regressions after the lifecycle corrections.

Final verification: **566 frontend tests across 128 files passed; TypeScript/production build passed; strict static audit returned zero findings; git diff --check clean.** Build entry 479.01kB / 139.90kB gzip. The first build caught unsupported Testing Library option types in new tests; those were corrected before this successful final build. No commit, push, deployment, dependency install, paid call or owner-data mutation was performed.


## October 26 — Optional chat setup and Focus view

Implemented the owner-approved compact creation panel, optional session aim, compact role selector, Thread settings, independent thread-list toggle and Focus view. Existing configuration is editable later; workspace explanation defaults are explicitly labelled. Conversation and settings drafts remain mounted across hiding/reopening; Focus restores prior sidebar/material choices.

Browser validation used only the isolated fake API at 127.0.0.1:5184. At desktop size, New thread retained name, role and aim after closing/reopening; creation saved its optional aim and opened a clean chat. Thread settings showed the saved aim and correctly scoped workspace defaults. A separate aim draft and composer draft survived settings/Focus changes. Vellum at 375×740 had no horizontal overflow (body width 375) and 476.5px of transcript space in Focus. Studio at 1440×900 correctly removed the masthead and used a single 900px app row. Side material was hidden in Focus and returned with its existing unfinished note intact. These are local browser viewport checks, not physical-device certification.

Independent source review found no concrete regressions. Additional recovery tests cover routing away during Focus, partial aim failure across panel closing, opening the existing thread without another aim write, and duplicate submits while pending. Final frontend suite: 571 tests in 129 files passed; TypeScript/production build passed; strict static UI audit zero findings; git diff --check clean. The backend and owner data were not changed for this feature.

Screenshots: [normal conversation](screenshots/2026-10-26/chat-normal-vellum.png), [Focus view](screenshots/2026-10-26/chat-focus-vellum.png).
