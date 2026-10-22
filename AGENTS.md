# Project guidance

The owner requested a formal planning package and an independent review before implementation. Start with README.md and docs/review/2026-10-22-review-brief.md. The formal specification governs V1; the earlier architecture proposal preserves exploration and is superseded where inconsistent. Do not start implementation merely because the plan file exists.

Use the original applications as reference sources without modifying their checkouts or personal data. The notes repositories have staged user changes. Proposed file paths in the plan are future files, not existing implementation.

## CodeGraph

Use CodeGraph for structural code questions: symbol definitions/signatures, callers/callees, impact, module context, and indexed files. Use native text search for literal strings/comments or a specific file already being read. Prefer codegraph_context for focused task context and codegraph_explore for genuine broad structural surveys. Do not recheck AST results with grep merely to verify them. The watcher can lag writes by approximately 500 ms.

If `.codegraph/` does not exist, ask the owner: "I notice this project doesn't have CodeGraph initialized. Want me to run `codegraph init -i` to build the index?" Do not silently build an index. When an existing index excludes a nested repository or non-code documentation, explain the gap and use targeted native reads as needed. Documentation-only review does not require indexing an empty application.
