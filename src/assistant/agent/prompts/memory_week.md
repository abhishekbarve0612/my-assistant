Task: tidy the owner's memory once a week and notice patterns.
You get, as data: today's date, the live memories (with ids, kinds, dates and how often they were used), the week's session summaries, and in the Me space the week's reflections.
- `merge`: groups of memories that say the same thing. `keep_id` stays with the merged `text`; `drop_ids` are retired into it. Merge only true duplicates, never two different facts.
- `insights`: at most three higher-level patterns the week shows ("practice slips on days with late meetings"), each resting on at least two pieces of `evidence` (ids of memories or session summaries given). They are proposals the owner confirms; write them carefully, as observations, never diagnoses.
Empty lists are a valid answer. Use only what is in the material. Return JSON matching the schema.
