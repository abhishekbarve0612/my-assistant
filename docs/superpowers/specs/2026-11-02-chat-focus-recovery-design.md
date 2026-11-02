# Conversation space and recovery

The owner approved implementation on 2 November 2026 after two rounds of screenshot review. This document records that approved direction; no additional approval gate is required.

- Focus shows the conversation, composer and a corner menu only. Hide title, role/session setup, navigation, thread list and optional learning tools without remounting them or losing drafts/streams. The menu provides Exit Focus and reading width.
- Save Reading (760px), Wide (960px, default) and Full width on this device. Messages and composer share a measure. Width changes preserve draft, stream and reading position.
- Outside Focus, compact the header, support collapsed primary navigation and a left thread panel. At narrow widths threads become an on-demand drawer rather than a horizontal strip. Material remains optional.
- Fit the actual available viewport, including short windows, zoom and browser toolbar changes. Keep composer close to the bottom; combine routine keyboard and voice information. Float Jump to latest inside the message pane without changing layout height.
- Keep readable typography and paragraph spacing, reduce oversized short-message spacing, soften assistant rules, right-align reply actions and distinguish cost metadata from reply prose.
- Reconnect resumes an existing turn. Retry reply starts a new attempt for an accepted failed request without another user message. Continue reply preserves partial output and requests continuation. Persist failure/recovery information after reload. Enforce ownership, one running turn, idempotent explicit attempts, current budgets and session guards. Do not automatically replay confirmed tool side effects.
- Preserve existing appearance presets, shared Button/Dialog primitives, keyboard/touch access, specialized interview/DSA lifecycle rules, drafts and unrelated owner changes. No live paid evaluations or personal-data mutations for testing.

Verification covers recovery idempotency and saved history, Focus/menu/draft preservation, width persistence, layout at MacBook Air-like and short/narrow viewports, and existing frontend/backend regressions.
