# Study modes and study rules

A study chat (the `study` and `tutor` roles) has a **mode**: what the chat is for right now.
The app, not the model, holds it. Other roles (Talk, interviews, DSA) have no modes.

| Mode | What it does | Tools it is offered |
|---|---|---|
| Chat (default) | Talk it through; plans and memory at hand | material, plan, write, practice |
| Ask | Answer only the owner's doubts; no unprompted lessons, no quizzing, no "where you left off" | material |
| Teach me | The Learn mode steps, one idea per turn | material, learning_map, learn_step |
| Drill me | Questions one at a time from your material, marked as you go | none: the server runs it |

The web and editor tools are added to any mode when the setup has them. A call to a tool
outside the mode is refused, so a model that copies an old call cannot reach it.

Fixed prompt per turn (tool definitions plus the stable prompt), measured on the real tool set:
before about 25.5 KB, Chat 20.7 KB, Teach me 12.2 KB, Ask 9.5 KB.

## How a mode reaches a turn

- `threads.mode` is the choice (`PUT /threads/{id}/mode`); each turn stores the mode it ran in
  (`turns.mode`), so a mode change never alters a reply already running.
- `agent/modes.py` lists the modes, their tools, the context blocks each leaves out, and the
  capability text. The study prompt keeps its explaining and planning rules; its list of tools
  is built from the mode (`behavior_text`), then the mode's own page (`prompts/mode_*.md`).
- Ask drops the blocks that invite a lesson: where you left off, follow-ups, recent attempts,
  open tasks, today's plan, recall due.

## What is fetched for a message

A short procedural message ("next", "I don't know", "interview me", "hint") is session talk
(`modes.is_session_talk`): no material is looked up and no memory is recalled for it. Other
messages are looked up as before. The "where you left off" note is shown as a dated hint, never
as an instruction, and is left out once it is more than 7 days old.

## Suggestions

`POST /threads/{id}/turns` may return `suggest: {"mode": ..., "rule": ...}` when the message
reads like "teach me", "I'll ask my doubts", "don't explain up front" or "give feedback after
every answer". The app shows it as a chip; nothing switches or saves by itself.

## Study rules

Short standing instructions (at most 8, 200 characters each) on a workspace
(`GET/PUT /workspaces/{id}/rules`). A thread may carry its own list instead
(`PUT /threads/{id}/rules`); `POST /threads/{id}/rules/reset` hands it back to the workspace's.
Rules are sent with every study turn as the last block of the volatile layer, where small models
weight them most, and are kept even for a short message.

## Drill me

The server holds the drill; the chat model is not asked to write its replies.

1. **Start.** Say what to drill and how many questions ("Spring Core, 8 questions"; 3 to 12,
   default 6). The app finds up to six passages in the workspace and the `drill_set` policy
   (conversation model) writes the questions once, each with key points and a quote copied from
   its passage. A question whose quote is not in the passage is dropped. If the material does not
   cover the subject, it says so and writes nothing.
2. **Each answer.** The `drill_grade` policy (the grading model, `ASSISTANT_GRADING_MODEL`)
   marks it correct, partly or wrong against the key points. The reply is the verdict, two or
   three sentences of feedback, the source passage quoted with its title and section, and only
   then the next question.
3. **Commands.** `hint` (first points to the section, the second gives the opening words, then
   no more), `skip` (shows what a good answer covers), `I don't know` (marked wrong without a
   model call, shows the answer), `repeat`, `end`.
4. **Evidence.** Wrong and partly answers are kept as attempts (`rubric_reviewed`, with the
   source location). Correct answers and skips are not.
5. **End.** The last answer, or `end`, ends the run with counts and what to revisit.

If marking fails (budget, provider), the question stays and the answer can be sent again.

The tables are generic (`engine_runs`, `engine_steps`, migration 1430) and `drill/engine.py`
holds a `Playbook` describing the kind of session: its policies, step limits, which results are
kept as evidence and how many hints. Mock interview moves onto the same tables in a later step.
