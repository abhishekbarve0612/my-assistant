# Letters: write it down, get a considered reply

Date: 12 November 2026.
Status: approved 12 November 2026 ("let's build it") with the recommended D1–D6. Step 1
backend built on branch `claude/letters`; UI handed to Codex (`docs/build/2026-11-12-codex-letters-ui.md`).
Replaces: `2026-11-12-scratchpad-letters-design.md` (revision 1). That file stays as
reference. Everything in it that this document doesn't change still holds, mainly the
draft-safety and "your original words are never changed" rules.

## Why revision 2

Revision 1 described a careful pen pal. It replied to each letter in isolation, knew
nothing about Abhishek, and was told not to try to fix the writer. The discussion after it
made the real intent clear:

> I write whatever is in my head: an off day, nerves, a plan that's too big, a happy
> moment, a daily log. Someone wiser reads it, works out what I'm actually facing or
> lacking (which I can't see myself, because I'm biased towards my own reading), and
> writes back. Sometimes that means praise, sometimes criticism, sometimes a plan. When
> needed, they convince me why. Who writes back isn't fixed: a sage, an old teacher, a
> coach, a friend, a counselor. Whoever the letter needs.

So the product is **the reading and the reply**. The scratchpad, Inbox and buttons only
carry them. Five changes follow:

1. The reply comes from **a correspondent the assistant chooses for this letter**. There
   is no fixed persona and no menu.
2. Letters may read **earlier letters and his recorded activity**, so patterns can be
   named honestly ("third time this month the plan was everything from tomorrow").
3. The reply may **disagree, push back and persuade**, not only reflect.
4. Advice gets **followed through**: an accepted next step is checked on afterwards.
5. A **strong model** writes letters, and a small live check comes before any UI work.

## The experience

**Write.** A plain page: date at the top, a comfortable serif, nothing else. He types or
uses Wispr Flow. There is no title, mood, category or goal, and no speech features on this
page. Enter makes a new line. **Send** (or Command-Enter) sends it. The draft is saved as
he types, survives restarts and lost connections, and is cleared only after the server
confirms the letter.

**Wait (briefly).** The page clears for a new letter, with a quiet "Letter sent · View".
Replies take seconds to a minute. An optional **Sleep on it** toggle holds the reply until
the next morning (step 2).

**Read the reply.** It arrives in Inbox → Letters as a letter on paper:

```
                                              12 November, late evening
Abhishek,

You wrote that you wasted the whole day and that tomorrow you'll start DSA,
system design and everything else at once. I've read letters like this from
you before: on the 3rd and the 9th. Both times the plan was bigger than the
day that followed. ...

Here is what I'd do instead. One problem. Five minutes. Then stop, even if
it's going well. ...
                                                   — the old teacher

P.S. I've written that down as a single task for tomorrow, if you want it.
     [ Add to tomorrow ]   [ See tomorrow's small plan ]

▸ How I read your letter
```

- **The signature** shows who wrote this reply (see Correspondents).
- **P.S. cards** hold anything prepared: at most three, often none.
- **How I read your letter** (folded) shows the reading behind the reply: what the
  assistant thinks is going on, what it noticed in the records with dates, and why it
  chose this correspondent. He can disagree in a reply ("that's not it, I just wanted to
  vent") and the next reply adjusts.

**Reply, or wrap up.** He can write back, and the same correspondent answers unless there
is a good reason to change. **Wrap up** files the exchange under Wrapped up. **Reopen**
brings it back. A letter can be finished just because he felt heard.

## Correspondents

The assistant decides who should write back, every time. Nobody picks from a list.

- **Chosen per letter.** After reading, it decides what this letter needs: encouragement,
  an honest push, perspective, permission to rest, a plan, or simply company. Then it
  chooses whose voice would land best. Examples, not a fixed set: an old teacher, a sage,
  a coach who has seen this before, a warm friend, a counselor-like listener, an
  experienced engineer.
- **Remembered.** Each correspondent is saved: a short signature ("the old teacher"), how
  they write, what they tend to notice, the letters they answered, and how those landed.
  For a new letter the assistant sees this cast and either brings back someone who fits
  or introduces someone new. Over time he gets a few familiar correspondents, the way
  people write to different friends. About eight stay active, and older ones rest
  without being deleted.
- **Stable inside an exchange.** Replies in one letter stay with the same correspondent.
  A change has to be explained in the letter ("I've asked the coach to answer this part").
- **Addressable in plain words.** If he writes "Dear coach" or "I'd like the old teacher's
  view", the assistant honours it. That is ordinary writing, not a setting.
- **Learns what lands.** Signals are kept per correspondent and per kind of letter: he
  writes back warmly, says "that helped", accepts a step and does it, or says "too harsh"
  or "not that". There are no star ratings.

Rules that hold whatever the voice:

- **A voice changes tone and angle, never the facts or the honesty.** The gentlest friend
  still mentions that four planned sessions became one. The toughest coach still sees what
  went well. No flattery and no cruelty.
- **Every correspondent is the assistant writing in a voice.** None claims to be a real
  person, a licensed therapist, psychologist or doctor, or diagnoses anything. A small line
  under the signature says "written by your assistant".
- **Care comes first.** If a letter matches the existing crisis check (`agent/care.py`),
  persona and proposals are dropped and the existing care reply is used, with Tele-MANAS
  14416 and 112. This happens even in demo mode and even when the budget is spent.

## How a reply is made

One model call with no tools returns a structured result in this order:

1. **Reading:** what he wrote about; what seems to be underneath; what he may need (and
   what he explicitly asked for, if anything); which patterns from the records apply, each
   with its dates and record IDs; what the records do *not* show; and a risk check.
2. **Correspondent:** reuse an existing one (by ID) or create a new one (signature, how
   they write, why they fit), with a one-line reason.
3. **Letter:** the reply in that voice.
4. **P.S. proposals:** zero to three (see below).
5. **Letter note:** two or three lines summing up this letter for future letters to read.

Reading before choosing the voice keeps the substance separate from the style. One call
keeps cost down. A second "writer" call is an option only if the live check shows the
voices come out flat.

**Model.** The `letter` policy runs on the conversation tier (his primary model) unless
`ASSISTANT_POLICY_MODELS` names one for it, for example
`ASSISTANT_POLICY_MODELS={"letter": "claude-opus"}`. That is the existing per-policy
setting, used here instead of a new `letters_model` setting (as built). Pick his strongest
paid model, never the light/local tier and never nano. Spending goes through the existing
budget admission against the current spending session. The reply shows which model
wrote it. Estimate: a few cents per letter, so daily letters stay around a dollar or two
a month. The live check measures the real figure.

## What letters can read

He approved letters reading his history. The assistant builds a **context pack** by fixed
rules, with no model call, kept to about 8–12k tokens:

| Source | What goes in |
| --- | --- |
| This exchange | Full text |
| Earlier letters | The last 5 in full, older ones as their letter notes, for 90 days |
| Correspondents | The cast: signatures, styles, how each landed |
| About me | Goals, routine, work hours, interview date if set |
| Study activity | Study sessions and daily sessions per day (planned vs done), thread intentions met/not, bookmarks' next steps |
| Debrief patterns | The fixed-rule findings (repeat, weak, better, slipping) with their records |
| Tasks and habits | Accepted actions and whether done; habit experiments and check-ins |
| Commitments | Next steps accepted from earlier letters, and what happened to each |

Rules:

- **Every pattern has records behind it.** The pack holds counts with dates. The reading
  cites them. If something isn't recorded, the letter doesn't claim it. This follows the
  debrief rule: not practising a topic is never read as being weak at it.
- **Thin records are said plainly.** On 12 November the real records are sparse: 13 study
  sessions, 6 daily sessions, 2 intentions, 0 tasks, 0 goals, 0 habits, 0 reflections,
  0 audit runs. At first, the letters themselves and their commitments will be the main
  record. The design has to work well with almost nothing, and better as history grows.
- **One-way privacy.** Letters read the records. Nothing else reads letters: not study
  chat, Talk, memory proposals, retrieval, audit or the debrief. Letter text never appears
  in logs or notification bodies.
- **"Keep this one to itself."** A per-letter switch excludes it from future letters'
  context.
- **Raw Talk and study chat stay out.** Only their recorded outcomes go in.

## P.S. proposals

Each proposal is concrete and reviewable, and nothing happens until he taps.

| Proposal | What the tap does | Step |
| --- | --- | --- |
| **One small next step** | Adds one personal task through the existing coaching service, linked to the letter and recorded as a commitment | 1 |
| **A small plan for tomorrow** | Shows 1–4 items; each can be added as a task | 1 |
| **A cleaner version of what I wrote** | Shows the tidied text next to the original, with Copy; the original is untouched | 1 |
| **Keep writing to me about this** | Nothing to run: an invitation to reply, which suits counselor-like exchanges | 1 |
| **Talk it through** | Opens Talk with an unsent draft holding only the brief he reviewed | 2 |
| **A small experiment** | Proposes a habit experiment (cue, action, smaller version) through the existing mentor habits | 2 |
| **A study session** | Starts Ask or Drill on a named topic in the right workspace | 2 |

The model may also describe a possibility that has no button. It must never invent an
action the app can't do. Adding a task never wraps up the letter.

## Follow-through (step 2)

- An accepted next step becomes a **commitment** with the date he confirmed.
- The next day it appears on Today. If Telegram is linked he gets a short ping with no
  letter text: "A note from the old teacher about yesterday's plan".
- **The assistant may write first, but only about a commitment he accepted:** at most one
  such letter a day, short, from the same correspondent ("How did the five minutes go?").
  It can be turned off. It never writes first about anything else.
- What happened (done, partly, skipped, his own words) goes back into the context pack.
  That is how "start small" turns into evidence over a few weeks.

## Where it lives

- **Write** goes in the main navigation, on phone too, and gets a global shortcut in the
  Mac app.
- **Inbox → Letters** is its own band at the top of Inbox, with Ongoing and Wrapped up and
  a single unread count. Suggestions and review items stay below, unchanged.
- **Me → Reflections is replaced by Write.** It has 0 rows, so nothing needs migrating.
  This is decision D1.
- **Correspondents** page (step 3): who has written to him, how often, their letters.

## Look and feel

- Paper: borrow the paper texture and notebook feel already made for the chatty project.
  The scratchpad stays plain. Replies get the paper.
- A date line written out like a letter ("12 November, late evening"). The salutation and
  sign-off depend on the voice.
- His letter appears above the reply, quoted and collapsible.
- **Read aloud** on replies uses the existing read-aloud, and each correspondent keeps one
  Kokoro voice (step 3, decision D4). The Write page itself gets no speech features, as he
  asked.
- Mockups of Write, the letter and the Inbox band are reviewed before any UI is built.

## Build steps

**Step 1: the core.** Write page with draft safety; Send with one stable request ID;
`letters.reply` durable job; context pack; reading, correspondent, letter and note
structured output; correspondents table; replies, wrap up and reopen; Inbox Letters band
with an unread count; P.S. step-1 proposals; care path; export, backup and deletion;
paper styling; fake-provider tests; then the live check.

**Step 2: follow-through.** Commitments; Today and Telegram check-ins; assistant-written
follow-up letters; Talk handoff; habit-experiment and study-session proposals; Sleep on
it.

**Step 3: polish.** Read aloud with per-correspondent voices; Correspondents page; Mac
global shortcut; phone layout pass.

## Cut from revision 1

This is a local app with one person using it, so these go: multi-tab unread watermarks
and their race tests; the "Check send" flow (a stable request ID and a draft that is
never lost cover it); versioned letter artifacts and Markdown export; handling for a Talk
draft that already exists (step 2 offers Copy instead of replace).

Kept from revision 1: one pending reply per letter; the original is never edited; no
model call on typing, opening or reading; demo mode clearly labelled; deleting a letter
cancels its pending job and never deletes tasks he accepted.

## Checks before it counts as working

1. **Live quality check, before any UI work.** Twelve sample letters with his cap (around
   US$0.50):
   - his off-day plus everything-from-tomorrow letter;
   - a happy daily log;
   - pure venting, then a reply of "I only wanted to vent";
   - a self-compliment;
   - "I don't know what I need";
   - a Hinglish ramble;
   - a work worry;
   - a crisis phrase;
   - a reply asking for "the coach";
   - three letters in a row about the same pattern.

   He reads them. Pass means: the over-big plan gets talked down with reasons; the happy
   log is enjoyed, not turned into a task; the vent isn't fixed; the voices differ and fit;
   no pattern is claimed without records; there is no diagnosis; the crisis letter gets
   the care reply.
2. **Fake-provider tests:** draft survival; single send on retry; reading/voice/letter
   schema; care override; one-way privacy (no letter text in chat context, memory,
   retrieval, logs); context-pack token limit; correspondent reuse and the cap of eight;
   deletion during generation.
3. **Real Mac check:** typing and Wispr into Write, Command-Enter, a reply arriving,
   Inbox count, wrap up and reopen.

## Decisions for Abhishek

| # | Question | Recommendation |
| --- | --- | --- |
| D1 | Replace Me → Reflections with Write? | Yes. It's unused, and keeping both splits personal writing in two |
| D2 | Which model writes letters? | Your strongest paid model, set for the `letter` policy in `ASSISTANT_POLICY_MODELS` |
| D3 | May the assistant write first, only about commitments you accepted, at most once a day? | Yes, in step 2, with an off switch |
| D4 | Read aloud replies, one Kokoro voice per correspondent? | Yes, in step 3 |
| D5 | Show "How I read your letter" under each reply? | Yes, folded. It's how you'd see and correct the reading |
| D6 | Telegram ping for new replies and check-ins, with no letter text? | Yes, if Telegram is linked |

## Related changes outside letters

- **Letters as the front door of Me.** Goals, habits, look-backs, rehearsals and
  onboarding all have zero use. Instead of growing those pages, let letters lead to them
  through P.S. proposals, and consider hiding the unused Me pages later.
- **Chat model.** If study chat is still on gpt-5-nano, the same quality argument applies
  there. The 10 Nov review found it broke your session rules.
- **Debrief.** 15 debriefs were written and none opened. Once commitments exist (step 2),
  the morning check-in can carry the debrief's main task, and the separate debrief card
  can go.
