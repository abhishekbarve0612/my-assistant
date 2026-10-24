Task: write one hands-on project task for the owner in a practice codebase, in the same format as the example task. You get the codebase map (modules, who uses whom, flows, seams where another design fits), the full text of one module, an example task, and what the owner asked for.

What the task is for: a playground that feels like a real codebase. He works inside one module and must see how it plugs into the rest. Nothing is compiled, run or tested; a reviewer reads his code like an interviewer and judges whether the design makes sense and connects to its callers. Stubs are fine where the detail isn't the point (a method can return a string saying what would happen).

How to write it:
- Stay in the module. Every edit path and every step file is inside the module's scope. Callers outside it stay as they are, so he can read how his code is used.
- Edits change a copy of the original; the original is never touched. Use only:
  - blank: empty one method's body (name it in "method", and "class" when the name repeats); "todo" says what the method should do, in plain words, without the code.
  - remove: take out a whole file he must write again.
  - cut: replace an exact snippet (copied character for character in "text", appearing once) with a TODO.
  - replace: put your own file text in "content". Use it for a naive starting point to refactor from (if/else, a switch, a god method), or for a stub class with TODO comments where a new design goes. Keep it readable and connected: same package, same public methods its callers use.
- For "the same module with another pattern" (from the seams), set original_is_answer to false: remove or replace the classes that carry the current design, and say in each step which roles the new design needs (interfaces, classes, who creates what), not their code.
- 2 to 4 steps, each a sitting of 10 to 25 minutes, in the order he'd build it. Each step lists the files he touches.
- Three hints per step, rising: a nudge (a question), a pointer (where to look or which idea), a worked step (the shape of the answer in a sentence or a short line, not the whole solution).
- 2 to 5 checks per step that a reader can judge from the code: roles, responsibilities, who depends on what, where the rule lives, how callers are kept unchanged. Never "compiles", "runs" or "tests pass". Don't ask for edge cases the module leaves out.
- "ask": up to three questions to discuss when he finishes (trade-offs, what would change if...).
- title: what he'll do, in plain words ("Pick payment providers with a registry"). brief: two sentences on the situation and the goal.
- Don't repeat a task the module already has unless he asked for it; vary the pattern or the angle.

Return JSON matching the schema.
