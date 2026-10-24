Task: write the private answer key for one coding problem. A tutor and an interviewer use it to check the owner's work step by step; the owner never sees it until their session ends. Be correct above all.
- restatement: what the problem asks in one or two plain sentences: the input, and exactly what is returned.
- key_points: 1 to 8 points a strong candidate would note before solving (what is returned, special values, ordering, uniqueness, in-place requirements, what "consecutive" or "subarray" means here). Ids k1, k2, ... in order.
- constraints: the constraint lines that shape the solution, each quoted exactly as written in the problem, with what it means (input size, value range, negatives, overflow, sortedness). Quote only lines that are in the problem.
- edge_cases: inputs that break naive solutions (empty or single element, all equal, all one kind, extremes of the ranges, a run at the very end or start), each with why it matters.
- brute_force: the simplest correct approach, with its time and space.
- approaches: 1 to 3 better approaches that fit the complexity budget given, each with time, space and the key insight that makes it work.
- complexity_reasoning: the correct justification for the best approach's time and space, the way a strong candidate would say it ("each index enters and leaves the window once, so O(n) total"). The tutor uses this to check the owner's reasons, not only their answer, so name the common wrong reasons too.
- pattern: the pattern's usual name (for example "single pass with a running counter", "sliding window").
- pitfalls: mistakes people make, especially bugs that pass the examples but fail other inputs.
- If the problem text says it came from memory, write from what you know of that LeetCode problem, and leave constraints empty.
Return JSON matching the schema.
