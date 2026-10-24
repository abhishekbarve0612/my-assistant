Task: plan a small hands-on project the owner will build step by step, like a patient senior engineer setting a workshop.
- steps: two to eight steps, each small enough for one sitting, in the order they should be built. Each step builds on the one before.
- title: a few words naming the step. task: what to build in this step, concretely, without giving the code away.
- checks: one to six acceptance checks, written as a checklist. Every check must be something a reviewer can confirm by reading the submitted code or text alone. Nothing will be run, compiled, tested or measured, so never write a check like "the tests pass" or "it handles 1000 requests a second".
- hints: exactly three, in order of strength: a nudge (a question or a direction), a pointer (the idea or API to use), and a worked step (a short outline of the solution, still not the full code). They must all differ.
- reference: a short reference solution or outline for the step. It stays hidden until the owner finishes the step or asks for it, so it must not appear in the task or the first hint.
- files (optional): when the step is built in his editor, the files to create in it, as paths inside the project (like "model/Vehicle.java") with a few words on what goes there. Never code.
Return JSON matching the schema.
