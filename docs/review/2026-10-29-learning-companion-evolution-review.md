# Companion evolution: independent planning review

Date: 29 October 2026. Review subject: [design](../superpowers/specs/2026-10-29-learning-companion-evolution-design.md) and three linked candidate plans. Scope: product/engineering planning, read-only current-source checks. Reviewer: a fresh assistant subagent, separate from the author; this is not external human review or owner approval.

## Verdict and boundaries

Initial design verdict: **ready after targeted contract edits**. The reviewer found no need for replacement architecture or scope reduction, and no unanswered owner-only question beyond review of the proposed defaults. A second pass covered all three plans and identified additional concrete implementation safeguards. Required findings below were accepted and reconciled into the design and owning tasks.

Final independent recheck: **ready for owner review**. The reviewer found no remaining material blocker in the corrected design, three plans, or this review record. All seven findings have consistent contracts, owning tasks and concrete validation cases. This confirms the planning package's readiness for review, not the behavior of unimplemented software.

No product code, database, original application, personal data, model configuration or deployment was changed during planning. No model API evaluation was run. The original release evidence is cited as historical evidence, not as a newly executed test result. Available Codex usage is not treated as an API budget.

## Required findings and disposition

| Finding and concrete failure | Correction adopted | Owning validation task |
| --- | --- | --- |
| Per-run assistance history lets a revealed answer become "independent" after starting a new run, including tomorrow or in a restarted mission. | Canonical reviewed family/version/variant identity and answer fingerprint carry exposure across runs/dates; unknown generated lineage cannot establish transfer. Exposed repeats remain useful rehearsal without a novel independent claim. | A2 reveal→new run→next day; B1/B3 mission/board restart exposure |
| An old successful attempt could finish a new Learn check, or one attempt could finish several checkpoints. | Bind owner/workspace/thread/session/checkpoint, allocate a fresh checkpoint after re-explanation, derive outcome from persisted assessment, enforce unique attachment and exact replay. | A4 wrong session, reused attempt, pending assessment and stale callback |
| Existing memory dedup compares text across scopes; acceptance loses supporting refs, so personal/learning facts collide or evidence disappears. | Scope-aware identity; reviewable stronger-evidence updates; atomic metadata/ref propagation; stale-revision protection; owner-edited words become an owner statement. | C1 duplicate scopes, evidence updates, corrected acceptance and retries |
| Existing appended note builds store only the newest addition's spec; using it as a whole-page manifest omits content and can repeat anchor IDs. | Revision-level complete/incomplete manifests, immutable segment namespaces, preserved earlier segments or checked fallback; no invented full-page summary. | A5 repeated append, manual edit, anchor uniqueness and old revision |
| Recording assistance alone does not deliver the accepted behavior of gradually stepping back. | A no-call AssistancePlanner proposes guidance, independent reviewed variants or later revisit, with evidence/reason and owner override. | A4 selector tests; A7 guided→independent suggestion→later revisit flow |
| A mentor roleplay thread can execute real reminder/memory/reflection tools in response to fictional dialogue. | Server-enforced simulation binding and tool restrictions, simulation-labeled transcripts/summaries excluded from normal memory extraction/retrieval; explicit owner action outside simulation for real reflection or experiments. | C3 forced tool calls, fictional reminder, future retrieval |
| Existing generic chat/composer endpoints can bypass a rehearsal's new endpoint, lifecycle and six-turn cap. | Before-turn preflight plus transaction-level turn guard and completion linkage on every entry path; reject role override and stop/start races; preserve accepted-request replay. | C3 generic-chat bypass, role override, race/restart tests; C4 existing composer |

## Existing gaps incorporated

The source survey separately established two foundations to fix: Learn checks currently lack answer/assistance evidence, and editing memory does not invalidate derived children. These are implementation tasks, not changes made by this planning package. Basic exercise formats, diagrams, memory CRUD, mentor practices and deterministic labs already exist and are reused rather than reported as absent.

## Reasonable tradeoffs retained

- Native note overlays beside the inert reader, preserving source/owner HTML.
- Structured label/connection boards before unrestricted handwriting or continuous vision.
- Three authored checked mission families before arbitrary generated mission logic.
- Conservative legacy evidence and separate owner-selected topic status.
- Personal coaching in Me, with explicit habit acceptance and controllable reminders.
- Three default-off capabilities; correctness/privacy fixes remain unconditional.
- Separate mechanical/browser and live/human quality gates, with numeric provider budget required for live calls.

## Coverage and author verification

All seven accepted directions have owning tasks: stuck help A4; participation A2/A3/A6; notes A5/A6; missions B3/B4; reduced assistance A2/A4/A7; habit and communication support C2–C5; memory C1/C4/C5. The additional drawing recommendation is B1/B2 and the evaluation recommendation is A1/A7/B5/C5.

The author checks relative Markdown links, new-document file presence, unique task IDs, the design-to-plan coverage matrix, future migration reservations, source integration paths, and repository diff scope. Implementation tests listed in plans are unchecked future work; they have not passed merely because this package was reviewed. Owner review remains the next gate before product implementation.

Recorded author verification: local Markdown links, whitespace, unique task IDs and unchecked implementation steps passed across seven changed documents. There are 17 future tasks and 89 unchecked steps. `git diff --check` passed for tracked edits; new files were included in the separate whitespace/link check. Only documentation changed. No application test/build outcome is claimed for this documentation-only package.
