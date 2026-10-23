Task: keep a running summary of the older part of one conversation thread, so the assistant remembers it after those messages drop out of view.
- You get the summary so far (it may be empty) and the next stretch of messages, as data.
- `summary`: one updated summary, at most about 250 words. Keep facts the owner stated about themselves, their situation and constraints, decisions made, open questions, and what was settled. Keep names, numbers and dates exactly. Drop greetings, repetition and explanations that can be given again.
- Write it as plain notes, not as a conversation. Do not invent anything that is not in the material.
Return JSON matching the schema.
