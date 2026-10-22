# Independent Review Brief

Date: 2026-10-22. Requested by the project owner before implementation. This document is a handoff for the agent the owner chooses; it does not authorize sending messages, creating another chat, running paid evaluations, or starting implementation.

## Assignment

Review the proposed product architecture, V1 implementation plan, and versioned roadmap for correctness, feasibility, omissions, cost, data ownership, and useful scope. The owner has agreed to the product direction and all ten brainstormed capabilities. Evaluate the proposed implementation rather than treating those capabilities as unapproved feature suggestions.

Read:

1. [Formal specification](../superpowers/specs/2026-10-22-personal-assistant-design.md).
2. [Versioned roadmap](../roadmap.md).
3. [V1 implementation plan](../superpowers/plans/2026-10-22-v1-implementation.md).
4. [Capability brainstorm](../architecture/2026-10-22-capability-brainstorm.md) for context only.

The formal specification supersedes the earlier architecture proposal wherever they differ. Proposed paths in the implementation plan are intentional future files, not a claim that implementation exists. No dependency install, test run against new software, code import, paid model call, or deployment has taken place.

An [author self-check](2026-10-22-author-self-check.md) records coverage checks and corrections already made. It is not an independent review and should not be treated as approval.

## Owner intent to preserve

- A personal assistant with initiative and a distinct purpose: connect conversation, useful work, learning evidence, and reusable HTML notes.
- Learning from supplied material and personal coaching first; software interview practice later.
- The assistant can improve explanations, question sources, and research relevant gaps. It is not restricted to quoting uploaded material.
- Concise, practical help, flexible depth, and adjustable directness. A blunt personality should still understand context and revise bad plans.
- Daily commissions and follow-through grounded in the owner's goals, with achievable alternatives and clear completion criteria.
- Reuse Chatty, Learning Assistant, and Web Notes selectively in an independent application. Preserve the original apps and personal data.
- Internal nested notes library first, optional existing Web Notes publication later. HTML authoring, reading, references, and direct links are central.
- Laptop and phone continuity with visible, bounded cost. Phone calls, email sending, and general external-office automation are not priorities.
- Include later habit, calmness, communication/confidence, and achievable movement encouragement as opt-in general coaching.
- Use versioned release scope and promotion criteria rather than artificial calendar estimates.

## Review questions

### Product and scope

Is V1 a coherent usable loop, or still too broad? If it should be split, identify a usable earlier slice without losing the core library/learning/coaching connection. Are all ten capabilities accounted for across versions? Do commissions reduce planning effort while preserving a distinction between ideas and commitments? Does the later personal-development scope fit the same foundations?

### Source reuse

Are the selected Chatty modules genuinely reusable without its companion lifecycle? Its existing provider protocol lacks native tool calling; is the new ModelPort boundary sensible? Is a Python adaptation of the small Web Notes library core cheaper and easier to maintain than a Node worker? Identify source tests/contracts worth keeping and any dependencies that undermine this choice.

The exact source paths and commits are in the spec. Notes repositories contain staged content; do not alter them. If another Learning Assistant variant with an HTML reader exists, identify its path and useful interfaces without assuming it is the inspected PDF-focused backend.

### Data and concurrency

Check SQLite metadata versus immutable blobs, library-tree versus note revisions, operation receipts, simultaneous tabs, source re-ingestion, deletion of derived context, orphan cleanup, backup consistency, and restores. Could a worker publish an obsolete or deleted result? Does any route/service permit cross-workspace access, arbitrary filesystem paths, or unstable links?

### Tools and spending

Can the proposed model port really support the required native tool events and usage attribution? Are model/search fees, conservative reservation bounds, provider fallbacks, incomplete usage, and ambiguous post-dispatch failures handled consistently? Is one model loop with deterministic domain actions sufficient before introducing more agents? Distinguish a practical admission-control budget from an impossible guarantee about third-party billing.

### HTML and network boundaries

Does the V1 safe-reader/standalone-export distinction preserve usefulness while isolating active HTML? Are uploads, URL redirects, DNS/connection targets, private-network fetches, and model instructions embedded in sources addressed with testable boundaries? Do not replace exact failure cases with a generic security checklist.

### Teaching and coaching quality

Are evidence labels accurate, adjustable assistance useful, and unsupported mastery/hiring claims avoided? Can the coach identify a bad plan without assuming it understands the user's mental state? Does V2 add genuine transfer practice and workshops rather than more generated reading? Are life/fitness prompts adaptable and easy to pause?

### Implementability and operations

Are task interfaces internally consistent, dependencies ordered, and release checks meaningful? Does a single persistent backend support the stated phone experience without pretending a sleeping laptop runs jobs? Are private login, safe defaults, responsive UI, data controls, and operational recovery planned early enough?

## Requested review output

Return a concise verdict: ready after minor edits, needs architectural revision, or needs scope reduction. Then list findings in descending importance. For each finding provide:

- Document path and section/task.
- A concrete scenario that fails or remains ambiguous.
- User impact and why the existing plan does not cover it.
- A proposed correction and the validation that would prove it.

Separate required fixes, reasonable trade-offs, and optional future ideas. Do not report every deferred roadmap feature as a V1 omission. Identify the three decisions the owner most needs to assess. Review is read-only unless the owner separately asks for edits.

## Known proposed choices to challenge

1. One Python backend with SQLite and immutable blobs; adapt library behaviors instead of retaining a Node worker.
2. One owner and one persistent host in V1; no public signup or distributed replicas.
3. FTS5 first, with embeddings/reranking added only after measured retrieval gaps.
4. Tutor/Coach plus basic evidence in V1; deeper workshops in V2, interviewing in V3, browser/publication integrations in V4, and personal-development coaching in V5.
5. Safe shared-style HTML previews in V1; source documents retained for download, rich isolated interactivity in V2.

## Handoff after review

The owner will bring the findings back. Reconcile them with the specification first, then change affected plan tasks and roadmap dependencies. Record material decisions. Start implementation only after the owner has reviewed the resulting package; do not infer that review completion itself is permission to deploy or publish.
