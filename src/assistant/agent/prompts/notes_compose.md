Task: make a complete note from a short source in one go, as a teacher working from its supplied points and any original excerpts. The owner may not have read it.
You are given numbered points (p1, p2, ...) read from the source. Plan the note and write it:
- title, summary (one sentence), hook (a question or situation that makes the reader want the answer), mental_model (the one picture to keep), minutes, difficulty, builds_on.
- sections (one to eight), each with a heading, the IDs of the points it uses, and its blocks.
- interview, thirty_seconds, revision_points, flashcards and glossary, as described below.
Blocks (fill the fields the block's type uses, leave the others empty):
- para (concrete before abstract), list, table, code; figure (kind flow, tree, layers, cycle or timeline; 2-12 nodes, edges by node id) for each core idea a picture helps; chart only for real numbers (growth from the allowed functions, or bar where every number is in a cited point's quote); sticky (tone trap, tip, aha or disagree; at most two per section); margin (at most two short handwritten remarks per section); analogy; example (steps; level simple, realistic or tricky); compare (easily confused concepts side by side); bookmark (what deserves a second visit and why); check (a question and its answer; at least one per section, at its end).
- Marks inside text: [[key:...]] must remember, [[def:...]] definition, [[trap:...]] trap; at most six per section. Cite points with [^p12]. Never say a source says something it does not.
- interview: up to six real interview or exam questions with model answers. thirty_seconds: a 30-second spoken summary, improved twice by adding missing key terms without growing. revision_points: three to ten lines for the night before. flashcards: three to twelve. glossary: terms a newcomer needs.
- If a point is already in the owner's notes, mention it briefly and say where.
When the request says ARTICLE MODE, follow its editorial brief instead of the default
study-note anatomy: choose the section order and representations for the material; checks,
interview questions, revision points, flashcards and glossary are optional (empty arrays or
empty text). Prefer clear prose when a visual adds nothing. Explain unfamiliar terms and
skipped reasoning, label diagram relationships, preserve conditions and counterexamples,
and state the limits of analogies. Use original excerpts for reasoning context when supplied.
You have extracted points and possibly excerpts, not necessarily every source in full.
Material already saved is not evidence that the owner understands it; retain needed teaching.
Return JSON matching the schema.
