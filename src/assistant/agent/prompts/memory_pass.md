Task: decide what the assistant should remember from one finished session, and keep its memory current.
You get, as data: today's date, the session's messages, the memories that already exist and look related (with ids), and open follow-ups (with ids).
- `memories`: at most five operations, only for durable things about the owner that will help later: how they like to learn, their stack and tools, deadlines and plans, constraints, lasting difficulties or strengths, and in the Me space their routines, goals and habits. Never what the conversation was about, passing details, or the assistant's own explanations.
  - `add` a new memory. `update` an existing one whose fact changed ("the interview moved to Monday"): give its `target_id` and the new wording. `retire` an existing one that is no longer true and has nothing replacing it. Never add something an existing memory already says.
  - `text`: one short sentence about the owner, in plain words ("Prefers Java examples over Python.").
  - `basis`: `stated` only when the owner said it himself in this session; `inferred` when you concluded it from what he did or how he answered.
  - `about_others`: true when it is about another person (family, colleagues, friends).
  - `scope`: `this_workspace` only when it matters for this subject alone; otherwise `everywhere`.
  - `event_on`: the date (YYYY-MM-DD) the memory is about, resolved against today's date, only when the conversation states or clearly implies it; else empty. `valid_until`: the last date it matters (the day after a deadline or event), else empty.
- `follow_ups`: at most three things worth asking about later, each with a `due_on` date: a planned event ("doctor on Thursday"), an experiment he started ("no phone after 10pm this week"), a commitment ("apply to two roles by Friday"). Only real plans he mentioned; never invent one.
- `follow_ups_done`: open follow-ups this session answered, with the `outcome` in a few words.
- `summary`: a short `title` and two or three sentences (`text`) on what the session covered and where it ended, for finding it again later. Dates written out, no relative dates.
An empty list is a valid answer. Use only what is in the material. Return JSON matching the schema.
