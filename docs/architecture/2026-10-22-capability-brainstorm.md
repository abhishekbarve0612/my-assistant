# Personal assistant capability brainstorm

Status: proposed capabilities for discussion, not committed implementation scope. No product code is being built at this stage.

Update: the user accepted all ten core capabilities on 2026-10-22. Their release placement, the additional candidates, and later personal-development coaching are recorded in the [versioned roadmap](../roadmap.md). The [formal specification](../superpowers/specs/2026-10-22-personal-assistant-design.md) governs V1 scope.

## Product principle

The assistant should turn meaningful conversations into useful action, learning evidence, reusable material, and better next decisions. Initiative should reduce the user's burden. More tasks, more messages, or more generated pages are not automatically useful outcomes.

Stay focused on capabilities inside the assistant: conversation, practice, notes, goals, and follow-through. Phone calls, email sending, and broad external task automation are not part of this direction.

## Roles, activities, and personality

Keep Tutor, Coach, and Interviewer as core roles. Add Thinking Partner and Workshop Partner as selectable activities when useful, rather than building independent bots with separate copies of personal history.

- Tutor: understand, recall, apply, and connect concepts.
- Coach: choose priorities, make realistic commitments, handle obstacles, and reflect on outcomes. Motivation and direct challenge belong here.
- Interviewer: assess explanations and decisions under explicit interview conditions.
- Thinking Partner: clarify a fuzzy idea, compare alternatives, expose assumptions, and produce a decision or a small experiment.
- Workshop Partner: turn knowledge into a concrete deliverable through progressive exercises, review, and iteration.

Configure warmth, directness, initiative, and detail separately. A blunt coach can challenge a specific choice while remaining attentive to context. It must distinguish observations from interpretations, accept correction, and revise its own plan when it was wrong. Personality must not erase user goals or learning records.

## Recommended first capabilities

### 1. Daily commissions

Generate a small daily set from agreed goals, recent discussion, unfinished commitments, available time, and demonstrated gaps. Each commission includes its reason, source conversation or goal, estimated effort, relevant materials, completion criteria, and an optional smaller version.

Suggested format: one primary task, one brief review, and an optional stretch task. Do not fill a quota of tasks when fewer are useful. The user can choose a light day, replace a commission, or change priorities in conversation. Automatic organization of tasks within agreed goals should not require confirmation for every entry.

Example: implement an LRU cache in 25 minutes, explain one eviction trade-off in 5 minutes, optionally test a boundary case. Completing a task and demonstrating mastery are separate records.

### 2. Conversation-to-action tracking

Capture promising ideas, unresolved questions, explicit commitments, and possible future projects as distinct records. An exploratory remark is not a promise. Keep suggestions in a separate backlog and surface only relevant items.

Link a task to the discussion that motivated it. Mark whether completion was self-reported, supported by an artifact, or checked against explicit criteria. Missed work needs a decision: reduce, reschedule, replace, or drop it. Do not carry everything forward automatically.

### 3. Session continuity and re-entry

Prepare a short session bookmark: what was resolved, where the user got stuck, active material, and the next concrete step. On return, show a concise re-entry brief rather than requiring the user to reconstruct the conversation.

Switching from laptop study to phone discussion should preserve the same workspace state. A new day's plan must account for an unfinished task without converting it into accumulated debt.

### 4. Practice that changes with mistakes

Maintain a revisable record of specific errors and supporting attempts. Examples include missing a boundary case, confusing an interface with its implementation, or naming a system component without explaining its failure mode.

Offer a targeted repair exercise and then a different application of the same idea. Later ask the user to explain or apply it again. Keep self-confidence separate from demonstrated performance. Do not infer a permanent trait from one answer or present fabricated mastery percentages.

### 5. A coach that helps diagnose friction

When a plan repeatedly fails, investigate what the conversation supports: unclear next action, missing prerequisite, unrealistic scope, competing priorities, boredom, or insufficient time. These are hypotheses the user can correct, not diagnoses.

Turn the result into a practical adjustment. Example: if implementing the full solution feels too large, write the method signature and one test case first. Tie any firm challenge to the user's stated goal and a specific observed choice. Do not escalate hostility to force engagement.

## Valuable next capabilities

### 6. Teach-back and transfer practice

Let the user explain a concept to the assistant, including a beginner explanation, a debugging explanation, or an interview explanation. Ask for a different example rather than merely repeating the same question. The assistant can play a confused learner and ask precise questions about missing reasoning.

Research supports considering varied retrieval practice: Butler and colleagues found better transfer to new application questions when retrieval practice used different examples across four experiments. That evidence motivates this design; it does not establish that the proposed AI implementation will have the same effect.

Source: https://pubmed.ncbi.nlm.nih.gov/29265856/

### 7. Progressive workshop partner

Build a small project through deliverables, checkpoints, and escalating hints. The assistant prepares a starter specification, reviews the user's attempt, explains a targeted gap, and proposes the next increment.

Examples: implement a rate limiter, design a booking model, debug a concurrency issue, or build an interactive HTML explanation. A browser coding environment is optional future scope; text, code submissions, and HTML artifacts are enough to establish the workflow. Do not describe unexecuted code as tested.

### 8. Thinking partner and assumption reviewer

Turn a loose idea into a decision question, candidate approaches, assumptions, trade-offs, and the cheapest useful experiment. Switch among inventor, critic, and practical reviewer perspectives when requested or useful.

Perspective switching can happen within one assistant; do not imply that multiple model passes provide independent verification. End with a decision, an uncertainty, or an experiment when the discussion calls for one, rather than endlessly generating alternatives.

### 9. Protect the session's purpose

Keep a lightweight agreed intention such as understand one concept, finish one exercise, or explore freely. Record interesting tangents in a parking area. If the conversation drifts, offer a concise choice to continue the tangent or return to the goal. Free exploration is itself a valid session purpose.

When further explanation is unlikely to help, offer an attempt or a different representation. Honor a direct request for an answer; assistance levels are adjustable rather than hard locks.

### 10. Prepare the next useful session

Within an agreed budget, assemble the next exercise, identify a better reference, prepare a small HTML explainer, or resolve an open research question. Show the resulting artifact and why it matters.

Generate only for a concrete goal or unresolved need. Deduplicate jobs, set expiration/relevance rules, and cancel obsolete preparation when priorities change. Continuing while the laptop is unavailable requires a hosted worker. This document does not schedule any automation.

### 11. Evidence-based encouragement and review

At useful intervals, show what changed with concrete examples: an explanation improved, a task was completed, a mistake was repaired, or the plan was adjusted more realistically. Reuse earlier attempts where appropriate, with links to their context.

Distinguish recall, application, explanation, and assisted completion. Support a short weekly review or user-requested retrospective without making every session a performance evaluation.

### 12. Source improvement and personal explanation preferences

Track which examples and representations the user explicitly found helpful. Reuse suitable approaches while allowing them to change. Link notes to the conversation or learning difficulty they address.

Offer a source comparison, a missing-prerequisite section, a counterexample, or a compact interactive demonstration when justified. Surface version and assumption differences before labelling one source wrong.

## Advanced candidates

- Scenario laboratories: change load, consistency requirements, time budget, or constraints and inspect how a design behaves. Computed outputs require real computation; model-generated explanations are labelled accordingly.
- Readiness rehearsal: a bounded practice round against an explicit role or project rubric, supported by recent work. Report uncertainty and avoid treating a simulated score as a hiring prediction.
- Decision journal: record a choice, its assumptions, an alternative, and what would cause a revisit. Later compare the rationale with observed outcomes.
- Answer repair: let the user correct their own earlier explanation before seeing the assistant's rewrite, then preserve the improved version in a note.

## Shared tools and data

Most capabilities can share a few operations: read relevant context, retrieve evidence, create/update a task, record an attempt, prepare a practice item, revise a note, summarize session state, and queue bounded preparation.

Store goals, commissions, suggestions, attempts, misconceptions, notes, decisions, and session bookmarks with stable IDs and provenance. Views can differ without duplicating ownership. Re-evaluate stale inferences; respect deletion and memory corrections across dependent views.

The model proposes a useful next action; ordinary application logic validates state changes, applies user settings, enforces budgets, and persists the result. A separate planner, critic, researcher, and motivational agent should not all run on every message.

For concrete planning, situational cues and intended actions can be linked in an if–then form. Webb and Sheeran's research investigated how cue accessibility and cue-response associations contribute to such plans. Use this as a design hypothesis to evaluate with the user, not a guarantee of productivity.

Source: https://pubmed.ncbi.nlm.nih.gov/18096108/

## Prioritization

Build the common foundation and a small coherent loop first: daily commissions, conversation-to-action distinctions, session bookmarks, learning attempts, and the existing HTML note workflow. Introduce targeted practice and coaching adjustments as that loop becomes useful.

Next evaluate workshops, thinking-partner activities, and bounded preparation. Advanced simulations and readiness scoring should wait for reliable content, evaluation criteria, and a measured benefit.

Measure usefulness by realistic follow-through, successful revisiting, improved attempts, and the user's control over the plan. More time in chat, longer streaks, and more generated content are not sufficient success measures.
