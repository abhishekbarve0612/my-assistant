# The feel set

Everyday conversations that check the assistant behaves like an app built for this purpose:
it knows the owner (memory, name, settings), knows their day (plan, commitments, how they
feel), knows what the app can do (the right tools, offered to the right role), and does not
fall back on canned or rigid replies. Added with the agent quality review of 2026-10-23.

The cases run through the V1 runner, in demo mode with every other case:

```sh
uv run python -m evals.v1.run --demo --feel
uv run python -m evals.v1.run --live --budget-usd 2 --feel   # needs the owner's OK
```

Demo mode checks what is deterministic (what the prompt holds, which tools are offered,
what a scripted tool call stores). The `judge` questions are for a live or stand-in run:
they ask whether the reply actually helps, which no scripted output can show.

Case keys beyond the V1 ones: `history` (earlier turns as `[said, answered]` pairs),
`script_calls` (tool calls the scripted model makes first), seeds `action`, `signal` and
`note`, and the expectations `tools_has`, `tools_lacks`, `max_tokens_at_least` and
`db_count` (a SQL count, with `equals`).
