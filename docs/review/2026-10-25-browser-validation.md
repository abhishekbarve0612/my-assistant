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
