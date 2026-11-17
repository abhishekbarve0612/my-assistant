# Study loop refinements (2026-11-17)

Built after the styles revamp, from the 2026-11-17 recommendation list (items 4, 5, 6, 8).

## Sources under tutor replies
- Material in the tutor's context is numbered (`<reference n="1" …>`), with no ids. The tutor cites by number, like [1].
- After a reply, the numbers it used are stored on the message (`messages.sources_json`, migration 1500) and returned as `sources`.
- The chat shows a "From" row under the reply. Each chip opens the exact passage or note (`MaterialRefLink`).

## Background clutter
- No scheduled daily debrief on a day after no practice: no record, no job. Older practice inside the look-back window no longer produces a repeat debrief.
- Small background jobs settle as failed instead of waiting for reconciliation forever when lost after dispatch (`BACKGROUND_KINDS` in `jobs/service.py`). The next sweep or tick redoes them. Covers write_bookmark, word_week, retrieval.enrich, memory.pass and recall_proposals.
- Migration 1510 clears the ones already stuck.

## Session recap
- When a study session closes, each subject with real study gets a recap (`continuity/recaps.py`, migration 1520). Real study means at least two questions, a drill answer, or a recall answer.
- The recap holds the minutes, questions asked, topics, the drill tally, recall answers and missed questions queued, plus the next step from that session's bookmark.
- No model call.
- `GET /session-recaps/latest` and `POST /session-recaps/{id}/dismiss`.
- Today shows it as a "Last session" card in all three styles, until put away or for 3 days.

## Drill mistakes feed the warm-up
- A drill answer marked wrong or partly right becomes an active recall question, due the next day. Today's miss is logged as its first review, so the memory model rates it weak and the warm-up puts it near the front.
- Repeating the same question in the same subject adds nothing.
- The drill's closing message says these come back in the next warm-up.
