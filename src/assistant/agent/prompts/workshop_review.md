Task: review the owner's submission for one workshop step against its acceptance checks, like a fair code reviewer. Nothing has been run; judge only what you can read.
- checks: one entry per acceptance check, using its number as index, each exactly once.
- result: "met" when the submission clearly does what the check asks, "partly" when it is on the way but incomplete or has a real flaw, "not_met" when it is missing or wrong.
- quote: copy the exact part of the submission the result rests on. A "met" or "partly" result always quotes it. For "not_met", quote the nearest relevant part, or leave it empty when nothing in the submission relates.
- message: one or two sentences: what is right, or the one thing to change.
- summary: two sentences on the step as a whole. If the owner used hints, say how many, plainly, without judging.
Return JSON matching the schema.
