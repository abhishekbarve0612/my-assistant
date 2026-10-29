# Maps from a goal, notes per topic, linked graph (2026-10-29)

This round is built from the plan at https://claude.ai/artifact/L24Ln1VbFs6DTrUF8CdbDg, after his "go".
The code is real, but it has only been tested in demo mode with the fake model. Live runs need his keys.

## What changed

- **Maps from a goal or a missed question.** On the Learn page, "Start from" offers three choices:
  - "A goal": type something like "become a frontend developer". No sources are needed.
  - "A question I couldn't answer": the map covers what the question needs underneath.
  - "My sources": works as before.

  An optional instruction shapes the map, such as "go deep on React" or "keep CSS short". Every
  map still waits for his OK.
- **Nested topics.** Topics sit under a parent, roadmap.sh-style, for example Frontend, then React,
  then Hooks.
  - A broad goal gets two or three levels at first, and a narrow goal stays nearly flat.
  - A map holds up to 60 topics at first and 300 after breakdowns. There are at most 12 topics
    under any one topic and at most 6 levels.
  - In the list, a parent shows "3 of 7" and folds open. "Next up" only picks topics with nothing
    under them, and checks both the topic's prerequisites and its parents' prerequisites.
- **Break this down.** Any topic with nothing under it can be broken down into the next level,
  with an optional instruction.
  - The new topics wait on the topic until he presses "Add these topics".
  - The answer is checked like a map: new keys, prerequisites that exist, no loops, and a topic
    never needing the topic it sits under.
- **Related topics across levels.** A topic can link to a sibling, to its parent's sibling, or to
  a topic in another branch.
  - These links come from the model, and from a topic's description naming another topic.
  - They show as "Related:" on the topic. Clicking one unfolds the map down to that topic and
    opens it.
- **Notes for each topic.** A topic's "Notes" section works like this:
  - It uses the topic's own sources first.
  - If the topic has no sources, "Find pages" searches the web (SearXNG first, which is free). He
    picks up to 3 pages, and those are saved as sources on the topic.
  - The price is shown before "Make notes". The notes engine then writes the note with the topic
    as its focus, and the note stays linked to the topic.
  - Learn mode tells the tutor about the topic's notes.
- **The graph.** The Learn page has a Topics/Graph switch.
  - The dots are topics, notes and sources. The lines are parent, needs, related, made for,
    mentions, typed links, builds on, and comes from.
  - Pointing at a dot lights up its neighbours. Clicking a topic opens it at its level, and
    clicking a note opens the note.
  - Filters can hide topics, notes or sources.
- **Typed [[links]].** Writing [[Title]] or [[Title|shown words]] in his own notes links to the
  note or topic with that title.
  - A link to a title that nothing has yet shows as a faint "missing" dot, as in Obsidian.
  - Each note now has a "Links" panel under it. The panel shows the note's links, which open what
    they name, the topics it is about or mentions, and a small graph of its neighbours.
  - The note itself stays in its sandboxed frame, so the links live in that panel, not inside the
    page.
- **Assistant tools.** `learning_map` can now:
  - propose a map from a goal or a question, with an instruction
  - propose a breakdown (`break_down`)
  - show where a topic sits, what is under it, related topics and its notes

## Not done, and why

- **Links inside the note page.** Stored notes render in a sandboxed frame with no scripts, so
  links there can't navigate the app. The Links panel under each note covers this.
- **Pan and zoom in the graph.** The graph fits itself to the box. With the 300-topic cap that
  stays readable. Pan and zoom can come later if a big workspace needs them.

## Checks

- Backend: the full pytest suite passes. It includes the new `tests/test_map_goals.py` (nesting
  rules, goal and question maps with and without a model, Break this down, related topics, notes
  for a topic, the graph and typed links, the API and the assistant tool).
- Web: the full vitest suite passes and `tsc --noEmit` is clean. New tests cover:
  - a goal map, then folding open and breaking a topic down
  - finding and saving pages and making notes
  - the graph opening a topic
  - a note's [[links]] opening a topic at its level
  - the layout being stable
- The web fake server replays `web/src/api/__fixtures__/maps-contract.json`. It was re-recorded
  from the real server and now includes a breakdown, a nested map, the graph and a note's links.

## After updating

- Migration 1210 runs on start. It adds the parent and depth to topics, related topics,
  breakdowns, and a topic's notes.
- Rebuild the web app. `update.sh` does this.
- To try it:
  1. On the Learn page, pick the workspace and open "Make another map".
  2. Choose "A goal" and make a map. Without a model, a goal that names a starter map uses that
     starter map; anything else needs the cloud model.
  3. Open a topic, then try "Break this down" and "Find pages" → "Make notes".
  4. Switch to Graph.
  5. In one of your own notes, type [[a topic's title]] and check its Links panel.
