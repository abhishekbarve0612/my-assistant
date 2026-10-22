# Personal Assistant

An independent personal assistant for learning, coaching, deliberate practice, and a growing HTML study library. The working name is descriptive; branding is not decided.

**Current stage: planning and external review. No application implementation has started.** The user approved the capability direction on 22 October 2026 and requested a formal review package before building.

## Read in this order

1. [Product and architecture specification](/Users/abhishekbarve/experiments/my-assistant/docs/superpowers/specs/2026-10-22-personal-assistant-design.md): intended behavior, V1 scope, architecture, data ownership, contracts, and acceptance criteria.
2. [Versioned roadmap](/Users/abhishekbarve/experiments/my-assistant/docs/roadmap.md): V1 through V5, all ten agreed capabilities, later candidates, dependencies, and promotion criteria. Versions express delivery order rather than dates.
3. [V1 implementation plan](/Users/abhishekbarve/experiments/my-assistant/docs/superpowers/plans/2026-10-22-v1-implementation.md): ordered, testable implementation tasks and exact interfaces.
4. [Independent review brief](/Users/abhishekbarve/experiments/my-assistant/docs/review/2026-10-22-review-brief.md): review questions, known trade-offs, and the requested feedback format.

The earlier [architecture proposal](/Users/abhishekbarve/experiments/my-assistant/docs/architecture/2026-10-22-assistant-proposal.md) and [capability brainstorm](/Users/abhishekbarve/experiments/my-assistant/docs/architecture/2026-10-22-capability-brainstorm.md) preserve exploration. The formal specification supersedes their architecture and delivery choices where they differ.

## Intended source reuse

- Chatty: `/Users/abhishekbarve/experiments/chatty` — selected conversation, model-provider, usage-accounting, and client foundations.
- Learning Assistant: `/Users/abhishekbarve/my-projects/ai-projects/learning-assistant` — selected extraction, retrieval, and source-context behavior.
- Web Notes: `/Users/abhishekbarve/learning/notes/web` — library contracts, folder operations, reading conventions, and HTML extraction behavior.

Implementation will produce a separate application in this directory. Source applications and their personal data remain separate. Existing source code has been inspected, not copied. This directory is not yet initialized as a Git repository; source import and repository setup belong to the first implementation task.

## Review handoff

Give the other agent this directory and ask it to start with the review brief. No message has been sent to another agent and no deployment, recurring automation, or external publication has been created. Incorporate review findings into these documents before executing the plan.
