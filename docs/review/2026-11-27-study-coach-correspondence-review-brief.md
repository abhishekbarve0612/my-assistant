# Independent Review Brief: Study Correspondence Revision

Date: 27 November 2026. This is a read-only assignment for an independent reviewer. It
does not authorize implementation, deployment, live Gmail access, paid model calls, or
changes to the committed Study Coach prototype.

## Assignment

Review the revised [feature specification](../superpowers/specs/2026-11-26-study-coach-design.md)
and [implementation plan](../superpowers/plans/2026-11-27-study-correspondence-implementation.md).
The earlier [26 November review](2026-11-26-study-coach-review.md) remains useful evidence,
but predates the owner-approved email-reply and replanning behavior; do not treat it as
approval of this revision.

## Owner intent to preserve

- A personal, letter-like study coach for a chosen interview-preparation target.
- Course platforms are useful resources, not masters of the learning order.
- Setup aligns the coach with the owner's target, urgency, pace, and working style; it does
  not require approval of a detailed daily syllabus. The assistant chooses the next useful
  work and shows a brief horizon only when asked.
- The coach may use retained, scoped learning evidence and check-ins to adapt difficulty and
  encouragement, but may not silently add unrelated subjects to the selected target.
- A verified reply should be able to shape tomorrow's work naturally. It must not turn the
  app into a general inbox agent or permit opaque high-impact changes.
- Consistency matters; streak pressure, shame, debt, diagnoses, and repeated nagging do not.
- When daily adjustment fails, pause and have an honest replanning conversation. Low-touch
  weekly reconnection lasts no more than four weeks before silence.

## Review questions

1. Can the proposed canonical-planner/evidence integration avoid the prototype's parallel
   encrypted-vault problem while preserving the requested protection boundary?
2. Is the inbound Gmail thread-matching model restrictive enough to exclude arbitrary mail,
   forwarded content, prompt injection, spoofed recipients, and duplicate/ambiguous events?
   Identify the minimum OAuth capability and durable records needed.
3. Are automatic next-step adjustments distinguished clearly from changes that require
   confirmation? Test explicit versus ambiguous email language, pause/resume, deadlines,
   target changes, and pace changes.
4. Does the replan circuit breaker correctly distinguish uncertainty/silence from failure,
   avoid a new nagging loop, and recover context on resume?
5. Can resource reordering and prerequisite suggestions remain explainable, useful, and
   target-bound without forcing the course provider's order or inventing unsupported claims?
6. Are delivery idempotency, sleep/wake, encryption copies, backup/restore, cost admission,
   and deletion specified early enough to make a safe implementation practical?

## Requested output

Return a verdict: `ready after minor edits`, `needs architectural revision`, or `needs
scope reduction`. List required fixes first. For every finding, give the document section,
a concrete failing scenario, user impact, correction, and validation. Separate reasonable
trade-offs from optional future ideas. Do not modify code or run live services.
