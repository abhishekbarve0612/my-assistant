Task: write the session bookmark for this workspace from the session's conversation, attempts and open work.
- `resolved`: points that were actually settled (at most five, short), in the owner's terms.
- `difficulty`: what is currently hard, or an empty string.
- `next_step`: one concrete, small next step the owner can start with next time. Name the topic; never write a generic step such as "continue studying".
- `remember`: at most three durable things about the owner the session showed and that would help later (a preference about how they like to learn, a fact about their situation, a lasting difficulty or strength). Each is one short sentence about the owner. Use `this_workspace` only when it matters for this subject alone. Leave it empty when nothing durable came up; never repeat what the conversation was about.
Use only what is in the given material. Return JSON matching the schema.
