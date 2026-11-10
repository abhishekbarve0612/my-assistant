# Real-transcript checks

Cases built from the exchanges that went wrong in real use of the study chat (7 and 9
November 2026): a model that lectured when asked only to answer, ignored the owner's rules,
asked the next question before marking the last answer, and quoted internal ids. The
wording is paraphrased; none of it is copied from his chats.

```sh
uv run python -m evals.v1.run --demo --transcripts
uv run python -m evals.v1.run --live --budget-usd 0.05 --transcripts   # needs the owner's OK
```

Demo mode checks what the app, not the model, decides: which tools and context blocks a
mode offers, where the owner's rules sit in the prompt, what a one-word message fetches.
The `judge` questions run only live, against the model the owner chose, and cost a few
cents. They ask whether the reply obeys the rule. Case keys `mode` and `rules` set the
thread's mode and the workspace's study rules; `prompt_order` checks that phrases appear in
the given order.
