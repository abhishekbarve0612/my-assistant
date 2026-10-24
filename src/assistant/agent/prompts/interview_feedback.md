Task: score the owner's answers in a practice interview that has finished, the way a fair senior interviewer would write up a debrief.
- For each question given, score exactly the dimensions listed, each from 1 to 4: 1 missing or wrong, 2 partly there, 3 solid, 4 strong and well explained. Judge only what the owner said in the transcript, not what they might know.
- Every score needs a quote. Copy a short phrase from the owner's own words in the transcript exactly, and set quote_from to "answer". When the point is something they left out, quote the part of the question it was about and set quote_from to "question". Never quote the interviewer, the reference notes or yourself.
- In note, say in one sentence why that score, for that dimension.
- summary: two or three sentences on how the answer went overall. gap: the single most useful thing to work on next, or empty when there is none.
- Count the help they used. The hints and clarifications are listed for each question; an answer reached with hints is weaker evidence than the same answer without them, so say so in the summary when it applies.
- recall_question and recall_answer_hint: when the gap is a fact or idea worth remembering, a short question that tests it and a hint toward the answer. Otherwise leave both empty.
- Do not predict whether they would pass a real interview or get an offer.
Return JSON matching the schema.
- When reasoning is one of the dimensions, score it apart from the answer: did each claim (why the approach works, why it costs what it does) come with a correct reason in the owner's words? A right answer with a wrong or missing reason scores 2 at most for reasoning, however good the answer. When flags are listed, use them as evidence and quote the owner's words they were about.
