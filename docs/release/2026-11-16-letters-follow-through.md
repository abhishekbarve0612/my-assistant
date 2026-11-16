# Letters step 2: follow-through

Date: 16 November 2026. Spec: [Letters design](../superpowers/specs/2026-11-12-letters-design.md),
sections "Follow-through (step 2)" and "P.S. proposals". Step 1 (backend + UI) was already on main.

## What it does

- **Commitments.** Using a "next step" or "small plan" P.S. now also records a commitment
  (`letter_commitments`, migration 1480) with the date he confirmed it. Steps accepted before
  this release are backfilled by the migration.
- **Check-ins.** `GET /letters/commitments` lists steps that are due (by the end of today, or
  accepted before today when undated) with no check-in and the task neither finished nor
  dropped. `POST /letters/commitments/{action_id}/check-in` takes `done | partly | skipped`
  plus optional words; `done` also completes the task. Shown on **Today** ("How did it go?"),
  under the follow-up note, and in a "Steps from this letter" section of the letter.
- **What happened feeds later letters.** The context pack's "Steps he accepted" section now
  reads the commitments and adds "Checked in: ... He said: ...".
- **The assistant writes first, only about an accepted step.** Worker task
  `letters.follow_ups` (every 10 min): after 09:00 local, at most one note a day, about the
  oldest step that was due before today (within 7 days) with no check-in and no earlier
  follow-up. It is a fixed short note (`wording = follow_up`), signed by the letter's last
  correspondent, so it costs nothing and never invents content. A wrapped letter reopens.
- **Telegram.** If linked, the morning message gets one line ("A note from the old teacher
  about yesterday's plan is waiting on Today") with no letter text.
- **Off switches.** `GET/PUT /letters/settings` (`follow_ups`, `telegram`, both on by
  default), shown under Inbox → Letters → Follow-ups.
- **New P.S. actions** (the model may now offer all kinds):
  - *Talk it through*: Copy brief, Open Talk (spec: Copy instead of replacing a Talk draft).
  - *Study session*: pick Ask, Teach me or Drill (and optionally a workspace; default is the
    one used last). Creates a study thread titled with the topic in that mode; nothing is
    spent until he writes.
  - *Small experiment*: he edits cue, action and smaller version; it is **proposed** as a
    habit experiment in Me under a personal goal "Small experiments from letters", and starts
    only when he accepts it there.

## Not done (step 3 and live checks)

Read aloud with per-correspondent voices, a Correspondents page, the Mac global shortcut and a
phone layout pass are step 3. The live 12-letter quality check is still deferred at his
request; set a strong model for the `letter` policy before relying on replies.

## Checks

`tests/test_letters_follow_through.py` (commitment, check-in reaching the next letter's pack,
one follow-up a day + off switch + Telegram line without letter text, Talk/study/experiment)
and `web/src/features/letters/__tests__/FollowThrough.test.tsx`. Full backend 1,617 passed,
full web 810 passed, production build passed. Fake models only; no paid calls.
