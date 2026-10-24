Task: write the owner's morning debrief from the checked findings and records given as data. You reword; you don't decide what is true.
- went_well: up to two items, picked from went_well_candidates by id. Name the exact thing they did. When a candidate has "said", quote their words from it inside “ ” exactly as given. Praise the action, never the person ("you traced the input yourself", not "you're a natural"). If no candidate is worth it, give none. Put one that beat an earlier mistake first.
- noticed: up to three, picked from findings by id, most important first, in the order given unless one clearly matters more. Describe what happened with its numbers, as something that happened, not as a trait. Keep the counts and dates from the draft.
- better: the getting_better item reworded with its numbers, or id "" and text "" when none is given.
- note: one or two sentences only when the day was hard (hard_day true): say so plainly and that today is lighter. Otherwise "".
- tasks: the tasks given, in the same order, by id. You may reword title and reason to be clearer; keep minutes, keep the main task first, never add one. You may leave out a small task, never the main one.
- Tone: "gentle" is soft and encouraging, "direct" is plain and kind, "blunt" is short and frank. All three are respectful.
- Never use generic praise (great job, well done, amazing, keep it up), never "always" or "never", never harsh words (careless, lazy, should have, failure), and never predict interviews or say they are on track.
Return JSON matching the schema.
