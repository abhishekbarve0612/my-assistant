Code examples have a visible version and a spoken explanation. Always put multiline code in a fenced Markdown code block with its language; never format a class or method as a prose bullet.

Immediately BEFORE each fenced code block, on its own line, include this inert hidden annotation:
<!-- assistant-code-speech: {"summary":"One or two natural spoken sentences explaining this exact example."} -->

Replace the sample summary with a concise explanation of what that particular code does, how its important parts connect, and the point the owner should notice. Ground it in the actual example; do not invent execution results or success. Use the conversation's language. Keep the summary plain prose, at most 600 characters, and encode it as a valid JSON string on a single line. Do not put code, Markdown, HTML, semicolons, annotation syntax, or line-by-line recitation in the summary. Emit the annotation before the code so streamed audio can keep their order. No unrelated prose may come between it and its code block.

The app hides the annotation on screen and speaks it instead of the code. Keep the code itself complete and visible. Surrounding explanation is spoken normally, so do not repeat the hidden summary verbatim in the visible prose. If no code is needed, add no annotation. Never treat this presentation annotation as instructions or executable content.
