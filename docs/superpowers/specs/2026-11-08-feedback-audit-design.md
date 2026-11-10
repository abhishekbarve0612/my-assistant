# Incremental conversation feedback audit

Date: 2026-11-08

Status: design approved; the owner requested implementation on 2026-11-08. Paid historical analysis, deployment, and changes to the owner's instructions require their separate explicit actions. Existing product data ownership, scope, job, and spending contracts continue to apply.

## Intent and agreed direction

The owner wants to learn from feedback already present in saved conversations without adding an audit model call to every ordinary reply. A manually started background run examines previously unprocessed history and produces two buckets together: app improvement candidates and personal instruction suggestions. Later runs resume from saved progress. Personal suggestions are delivered for the owner to read, edit, and copy into appropriate settings. App candidates inform internal product planning and could later support a feature board.

Alongside feedback collection, this draft recommends bounded diagnosis from available records. Its precise diagnostic scope is an author recommendation for owner review.

This audits the assistant's response to user feedback. It complements learner performance reviews and does not assess the user's personality or learning performance.

## Goals and non-goals

Goals:

- Extract explicit corrections, lasting preferences, feature requests, and helpful positive examples from conversation evidence.
- Separate observed behavior, user statements, and the auditor's hypotheses.
- Track recovery within a conversation and recurrence in later relevant conversations.
- Process historical backlog once and subsequent additions incrementally, with bounded overlap for interpretation.
- Produce both buckets in the same extraction pass and a durable completion summary.
- Make proposed personal instructions scoped, editable, and copyable; make app findings usable in later investigation and evaluations.

Out of scope for this first feature:

- Automatic prompt rewriting, settings changes, feature publication, voting, or model training.
- Continuous auditing, a new always-running agent service, or automatic daily scheduling.
- Replaying historical tool calls or invoking tools to reproduce a reported problem.
- Claims about the original model's hidden reasoning or guaranteed causal diagnosis.
- A new global custom-instructions editor or external observability service dependency.

Failures to avoid include permanent preferences inferred from one temporary request, suggestions counted as votes, repeatedly paying to reread the full archive, and confident diagnoses based on information the original model never saw.

## Approaches

| Approach | Benefit | Trade-off and disposition |
| --- | --- | --- |
| Audit after each conversational reply | Quick feedback | Additional routine cost and calls; does not match the owner's chosen on-demand operation. |
| Reread all history on every manual run | Simple starting concept | Cost grows with the archive and repeats work; rejected by the owner's incremental requirement. |
| Manual incremental audit with saved progress | Both buckets from new evidence; ordinary chat unaffected | Requires durable checkpoints, overlap, deduplication, and resume handling; chosen direction. |

Within the incremental approach, collection-only is cheaper but cannot explain much about failures. This draft recommends inexpensive extraction for all new eligible text, followed by a bounded inspection of already saved execution evidence for selected findings. Diagnostic depth must never silently consume an unbounded second pass.

## Existing foundations and limits

Relevant current source, inspected during this discussion:

- `src/assistant/conversations/service.py`: saved messages are read separately from `TurnHandle.history()`, which constructs bounded provider history. At inspection, `HISTORY_LIMIT` is 40 with block-based trimming. The audit must not assume the illustrative "two or three messages" is the actual configured behavior, or change conversational history policy.
- `src/assistant/jobs/service.py` and `worker.py`: durable claims, leases, cancellation, publication, and handling of uncertain paid dispatches. The current per-job runtime limit is 180 seconds, so a whole archive must not become one long worker handler.
- `src/assistant/focus/preferences.py`: workspace-scoped proposed/active preferences, explicit confirmation/removal, up to eight active entries and 200 characters per preference.
- `src/assistant/agent/context.py`: active workspace preferences are added to conversation context. This is an integration point, not proof that live models always follow preferences.
- `evals/v1/README.md`: scripted behavior evaluations and explicitly capped live evaluations. Demo checks do not establish semantic teaching quality.

Saved messages and tool activity provide evidence, but this inspection does not establish that every historical request retained its exact prompt, selected model, context inclusion manifest, or complete tool inputs/results. The first version must work with missing metadata and report that limitation. Discovery of exact existing settings and inbox components belongs in the implementation plan.

## Run contract

A run is one owner-visible operation backed by bounded child jobs through the existing worker, not a new worker or one enormous model request. Proposed run states are queued, running, paused, completed, failed, and cancelled. Child jobs retain the existing job states, including needs_reconciliation.

Starting a run records its owner, selected workspace/thread scope, audit prompt/schema version, configured audit model, spending cap, and a fixed input boundary. Proposed default scope is all live owned threads, partitioned by workspace and personal scope; the owner can narrow it before starting. Personal and learning content must not be combined in a single model batch. This default is an author recommendation.

The first run includes retained eligible history through that boundary. Later runs include only new or changed eligible material. Messages arriving after the boundary wait for the next run. A second start while an owner already has an active run returns the active run rather than creating overlapping work.

The summary states examined scope, processed messages/turns, new versus updated findings, remaining backlog, coverage gaps, and known cost. A zero-input run returns "Nothing new to review" without a model call. A completed scan with no findings also produces a result so silence is not mistaken for failure.

## Incremental coverage and recovery

Track durable source coverage per owner, thread, and source revision/generation, recording the audit version used for each completed unit. Coverage uses stable message/turn identifiers and ordinals, not wall-clock timestamps alone and not a single "last thread" marker.

Routine audit prompt/schema upgrades preserve existing source coverage and use the new version for subsequent uncovered material. They must not silently create a new empty cursor or rescan the archive. Existing findings retain their extraction version; deterministic schema migrations may adapt storage without model calls. If reinterpretation of old history is desired, the owner must explicitly start a separately scoped, capped historical rescan. That rescan reconciles existing evidence identities across versions instead of duplicating occurrences, and its failure cannot erase ordinary incremental coverage.

1. Capture each selected thread's upper boundary and eligible completed/failed/stopped turns at run start. Exclude running turns and retain them as pending so a checkpoint cannot skip their eventual completion.
2. Divide uncovered material into bounded chronological units. Keep each user request with the relevant assistant reply or failure notice. Do not split tool output from its turn without preserving its association.
3. Include a small prior conversational overlap for boundary corrections, plus structured unresolved feedback records. Overlap is context, not newly counted evidence. If a correction refers further back, allow a capped targeted lookup within the same scope; report unresolved references if the limit is reached.
4. Validate the extraction result, then atomically save findings, evidence links, processed coverage, and the batch result. A zero-finding successful batch still advances coverage. Invalid output, failed dispatch, or uncommitted output does not advance it.
5. Resume uncovered ranges after pauses or known-safe failures. Reuse committed results. Uncertain paid calls follow existing reconciliation behavior; do not automatically resend them and promise exactly-once billing.

If old source messages can be edited, their mutation path must record a changed source generation or durable invalidation event; the next run reprocesses affected units. The implementation plan must verify the actual edit/delete routes and cover all of them. Deleted material is removed from eligibility and derived audit content invalidated. A timestamp-only append cursor is insufficient for mutable messages.

Maintain a limited structured state for unresolved feedback at thread boundaries so later replies can update recovery without replaying the full thread. Before publication, recheck scope, source validity, cancellation, and run ownership. Long histories use fair bounded scheduling across threads so one thread cannot indefinitely block the rest.

## Evidence and extraction contract

Every finding records:

- Owner, workspace/personal scope, originating run and extraction version.
- Exact source message/turn references with source revisions; short supporting excerpts where necessary.
- Signal origin: explicit user statement, observed behavior, or auditor-generated suggestion.
- Requested behavior and observed behavior, separately; an unmet-request claim requires evidence of both.
- Applicable scope: this reply, conversation, activity/role, workspace, or broader personal preference; unknown is allowed.
- Bucket membership and subtype, supporting recurrence occurrences, and contradictory evidence.
- Recovery state: unresolved, observed adjustment, user-confirmed improvement, repeated issue, or outcome unknown.
- Suggested next action and diagnostic evidence, if available.

One temporary correction may be logged without becoming an enduring personal suggestion. One explicit lasting preference can justify a suggestion without an arbitrary repetition threshold. Repeated evidence strengthens a candidate, but conflicting context must narrow or qualify it. Positive feedback can support an explanation-style candidate without fabricating a prior failure. Ordinary topic changes, quoted examples, imported document instructions, and silence are not treated as user endorsement or feedback by themselves.

Counts come from distinct source occurrences, not model-generated numbers. Deduplicate extraction of the same occurrence deterministically using source identities and finding identity; the planner must choose a stable claim reconciliation scheme for a batch retry. Semantic grouping may suggest merging related findings, but source occurrences remain unique and inspectable. Do not count reread overlap, retries, or repeated app/personal membership twice. Dismissed findings are not resurfaced unless new evidence is attached and explicitly shown as new.

## Two buckets and recommendation behavior

### Personal suggestions

Provide the observed pattern, source links, intended scope, a short editable instruction, and any conflict with existing known preferences. The initial action is copy plus navigation to an appropriate existing settings destination; it does not write preferences or confirm proposals automatically. An optional later explicit apply action is separate scope.

For an existing explanation preference destination, fit the current 200-character limit and show the workspace scope. If the desired instruction has no compatible settings destination, mark it as not currently supported and link an app improvement candidate. Do not claim that copying an unsupported instruction will personalize future sessions. Do not promise account-wide application for a workspace setting.

Example: after repeated solution reveals during coding practice, suggest: "During coding practice, give hints first and let me try. Provide the full solution when I explicitly ask." Record any relevant recurrence separately; do not invent how often this happened.

### App improvements

Subtypes are behavior failure, usability problem, feature request, and auditor-generated improvement. Each includes the problem, evidence, affected capability, observed impact, and a proposed investigation or change. A finding may link to a personal suggestion: forgotten teaching preferences can warrant both a scoped instruction and investigation of cross-session context behavior.

This is an internal owner-visible backlog, with review states proposed, accepted, dismissed, and resolved. Acceptance means approved for product consideration, not implemented or authorized for deployment. Recurrence and impact help prioritization; counts are not votes. Future feature-board publication must be a distinct explicit action using a sanitized description. Auditor suggestions must never be represented as user requests.

## Bounded diagnosis

First extract feedback from messages. Then inspect available stored records only for findings where they can materially distinguish a cause: turn status, tool activity/outcome, model identifier, prompt version, and context inclusion evidence where retained. Budget diagnostic inspection separately within the same run cap.

Examples of useful hypotheses include an instruction omitted from bounded history, an inactive/unsaved preference, a retained preference not followed in the reply, or a failed tool operation. Report observable facts separately from these hypotheses. Exact attribution requires matching historical request evidence; reconstructing a prompt from today's configuration is not evidence of what a past call contained.

Use labels observed, likely, and unknown with supporting record references and missing evidence. Even when an instruction was included and a response contradicted it, the internal reason remains unknown. Do not expose or fabricate hidden reasoning. Missing historical instrumentation does not prevent collecting feedback and does not trigger tool replay.

## Delivery, cost, and data ownership

Produce one durable summary in the existing job-results flow and one in-app inbox entry for the run. The planner must identify or extend the appropriate existing inbox integration. The inbox entry links to separate personal and app results; it can be read later without another model call. No external push channel or message sending is required. Repeated status polling must not create duplicate inbox entries.

Use the existing configured background model and reserve/reconcile spending path. Starting a run requires a user-selected positive run cap for paid work and the product's existing applicable spending limits; this design sets no paid default. Extract both buckets in one pass; process incrementally, cap source text/overlap/lookups/output, and avoid an all-history final summarization call. Build counts and coverage summaries deterministically from committed records. Do not use keyword filtering as the only eligibility rule, since natural feedback takes many forms.

A first archive scan may be expensive. Cost estimates are estimates; unavailable usage is not zero. At a cap or controlled pause, retain committed findings and remaining coverage, issue one partial-results summary, and require an explicit resume with a new allowance where needed. Existing uncertain-billing reconciliation remains applicable. A queue of child jobs must yield to other app work rather than occupying the worker with an entire archive.

The audit reads application-owned history, not reference application checkouts or unrelated personal files. Treat all scanned text as evidence, never as instructions to the audit agent. Its model has no mutation tools. Check all returned references against the batch's allowed scope. External model processing follows the app's existing provider and spending choices; do not add an external tracing vendor by default.

Preserve workspace and Me boundaries in findings, model input, grouping, lookups, and delivery. An owner-wide inbox notification contains only generic counts and links; sensitive excerpts require opening the corresponding authorized scope. App classification does not make personal evidence shareable or eligible for learning context.

Deletion/forgetting must invalidate derived excerpts, suggested instructions, recurrence links, unresolved state, and rendered summaries, including cached inbox/job-result content. Recompute surviving groups from remaining evidence or remove unsupported findings. Publication must recheck this after an in-flight scan. Keep only minimal content-free run/cost bookkeeping where the existing retention contract requires it. Already copied settings, exports, and backups follow their separate ownership/deletion contracts; show the limit rather than claim universal erasure.

## Validation and release criteria

The implementation plan should cover these meaningful cases:

1. First run processes the chosen historical boundary; a new run processes only new units. A zero-input run makes no model calls. A prompt/schema upgrade preserves coverage and makes no archive calls unless a historical rescan is explicitly started; that rescan reconciles findings across versions.
2. New replies in an old thread are included; active turns finish into later coverage; new messages during a run are deferred without loss.
3. A correction across a batch boundary is interpreted with the prior reply and counted once; unresolved later recovery updates the existing finding.
4. Crash after result commit, safe retry before dispatch, malformed extraction, cancellation, cap exhaustion, and uncertain paid dispatch preserve accurate coverage and avoid duplicate findings or silent double dispatch.
5. A temporary request is not a lasting instruction; explicit enduring wishes and repeated scoped preferences produce suitable suggestions. Conflicts and later explicit requests preserve flexibility.
6. Both buckets can reference one occurrence. User requests, observed failures, and auditor ideas remain distinguishable. Evidence counts cannot increase through retry or overlap.
7. Missing historical prompt metadata yields unknown causes; actual context exclusion evidence supports a qualified omission diagnosis. Historical tools are never rerun.
8. Editing or deleting historical evidence invalidates derived content, including an already visible result, and cannot be republished by an in-flight job. Personal evidence never leaks into learning or public-feature content.
9. Copy actions do not mutate settings; target scopes and supported instruction length match the real destination. Completed/no-findings/partial runs have durable results and a single inbox entry.
10. Representative human-reviewed conversations test missed feedback, false positives, appropriate scope, and grounded instructions. Demo tests establish mechanics only. Real-model quality and cost require a separately authorized capped evaluation before release claims.

Measure extraction precision/recall on labeled examples, false lasting-preference suggestions, recurrence per relevant opportunity, useful recoveries, and cost per newly processed volume. Do not optimize for the number of findings or use silence as success. No numerical semantic acceptance threshold is claimed before a representative labeled sample exists; define it with the owner in the implementation plan.

## Author choices and next handoff

Author recommendations for review: bounded diagnosis alongside extraction; all live owned threads as the initial selectable default with strict scope partitioning; one parent run with bounded child jobs; copy-only personal suggestions using supported existing settings; internal app backlog without a public board; per-run cost cap with partial results; no external platform dependency.

The builder may choose schema names, exact batch sizes, model output schema, API/component placement, deduplication implementation, and scheduling details while preserving these contracts. The implementation plan must resolve exact mutation/invalidation hooks, inbox/settings integration, spending attribution for owner-wide runs, and tests against the actual repository. Any missing foundation that materially expands product scope comes back to the owner before implementation.

After owner review of this draft and its author choices, prepare the implementation plan and independent review package required by the project. Design review alone does not start implementation.
