# Versioned Product Roadmap

Date: 2026-10-22. Status: review draft. Versions express dependency and release order, not calendar estimates. [Formal specification](superpowers/specs/2026-10-22-personal-assistant-design.md) defines V1; [implementation plan](superpowers/plans/2026-10-22-v1-implementation.md) contains executable tasks for V1 only.

The user accepted the ten capabilities discussed in the brainstorm. This roadmap retains all ten and the later candidates. Deferring a capability means preserving its data/interface needs now and evaluating its deeper implementation at the assigned version; it does not mean removing it.

## V1 — A useful personal learning and coaching loop

**Outcome:** study, practise, save useful notes, choose achievable work, and return to it across laptop and phone browsers.

Deliver:

- Independent Chatty-derived foundation, private owner login, persistent workspace/thread history, Tutor/Coach modes, directness/detail/language settings, and a working demo provider.
- Internal nested HTML notes library with stable links, revisions, safe previews, history, trash, and recovery. Read selected existing Web Notes content without modifying it.
- HTML/text and digital-PDF ingestion; multi-source full-text retrieval with working source references. General explanation is allowed beyond supplied context.
- Small, budgeted search/fetch capability when configured. Every model/tool step is accounted for; direct conversation does not require a separate planning call.
- Goals, suggestions, commitments, unresolved questions, daily commission proposals, time budgets, smaller versions, and explicit action transitions.
- Attempt capture and basic feedback/repair exercise; evidence types distinguish self-report, submitted work, rubric review, and executed checks.
- Session bookmarks and re-entry, editable personal preferences, provenance, deletion/export, and durable queued work.
- Responsive Today/Workspace/Library/Settings views; clear errors, preserved drafts, stopping and reconnecting without duplicate paid work.

Exclude from this release: automatic Web Notes writes, browser extension, arbitrary desktop access, full interview simulations, code execution sandbox, rich interactive generated JavaScript, automatic recurring coaching, medical or fitness programming, graph database, and routinely parallel model agents.

**Release gate:** pass the formal V1 acceptance cases and deterministic test suite, verify laptop/phone layouts, restore a backup successfully, and complete an owner-reviewed live-provider sample with known total costs. Credentials/budget values are configuration, not defaults that permit unpriced calls.

**Decision after use:** inspect whether commissions are realistic, references are useful, bookmarks reduce restart effort, and saved notes get used again. Improve friction before adding more capability.

## V2 — Adaptive learning, workshops, and better thinking

**Depends on:** stable V1 attempts, source locations, note revisions, goals, and bookmarks.

Deliver in separate small slices:

1. A revisable misconception record linked to multiple attempts; targeted repairs and teach-back.
2. Recall/review scheduling and varied application exercises. Selection accounts for evidence and recent practice rather than fabricated mastery percentages.
3. Workshop Partner: progressive small projects, acceptance checks, hint levels, review, and useful next increments. Start with submissions and rubrics; add isolated code execution only under a separate sandbox design and resource limits.
4. Thinking Partner: assumptions, alternatives, practical experiments, perspective switching, and a decision journal. Multiple perspectives are not described as independent verification merely because a model produced them.
5. Session intention, tangent parking, adjustable assistance depth, and explanation preferences from explicit feedback.
6. Bounded proactive preparation linked to a real goal: next exercise, better reference, source comparison, or HTML brief. Quiet completion cards show useful results. No continuous research loop is assumed.
7. Optional OCR, local embeddings, hybrid retrieval, and conditional reranking, each introduced only if an evaluation identifies a gap.
8. Interactive learning pages and scenario laboratories, using an isolated renderer and explicitly bounded compute/network permissions. Preserve a static readable version.
9. Evidence-based retrospectives showing concrete improvement and plan changes, with owner control over frequency.

**Promotion criteria:** generated exercises have checked expected answers/rubrics; source references remain resolvable across revisions; reviewed examples demonstrate useful feedback; scheduling remains explainable and adjustable; queued preparation stops when inputs/goals become obsolete. Compare retrieval quality, latency, memory use, and cost with the V1 baseline before adding heavy dependencies.

**Hold/defer rule:** if varied practice or proactive preparation is repetitive, expensive, or frequently ignored, revise selection and workload before expanding it.

## V3 — Software engineering interviews and readiness practice

**Depends on:** V2 practice generation, attempts, rubrics, and useful learning evidence.

Deliver:

- Interviewer sessions for DSA, OOP, LLD, HLD, system design, debugging, and software-engineering trade-offs.
- Explicit topic, level, timebox, hints policy, and rubric. The user can request interviewer, practice-with-help, or retrospective behavior.
- System-design clarification and trade-off assessment; LLD/OOP modeling exercises; DSA reasoning and boundary-case review.
- Delayed feedback when simulating an interview, with an explicit exit into tutoring when requested. Do not leak a reference solution prematurely by default.
- Readiness rehearsal grounded in recent attempts, plus targeted commissions for gaps. Show evidence and uncertainty instead of predicting hiring outcomes.
- A question bank with provenance/version information and checked reference material; avoid blindly accepting model-generated questions or rubrics.
- Optional whiteboard/code workspace only if submission-based practice is insufficient and execution/isolation requirements have been reviewed.

**Promotion criteria:** rubrics distinguish explanation, correctness, trade-offs, and assistance used; a calibration set produces useful feedback; interview sessions genuinely differ from ordinary chat; weaknesses lead back to specific material and practice without inflating certainty.

## V4 — Browser study context and optional Web Notes publishing

**Depends on:** trusted V1 note/revision APIs and V2 ingestion/preparation behavior. This version may be promoted ahead of V3 if manual source transfer becomes the dominant friction.

Deliver:

- A user-invoked browser extension for selected text or readable page content, with URL/title/section metadata and a capture preview.
- Captured content can come from many pages already rendered after login; support is tested per target site. No promise of accessing every embedded player, protected frame, or video-only course.
- A destination adapter for Web Notes: create/update a page, map folder hierarchy, keep destination IDs/revisions, and return confirmed links.
- An authenticated local bridge or hosted API suitable for the deployment; do not remove the existing development-only guard to expose it publicly.
- Explicit publication settings per destination/folder, duplicate-safe retries, conflict recovery, and separate saved/pushed/deployed/live states.
- Optional MCP adapters where a supported connector reduces custom integration work. Internal services remain usable without MCP.

**Promotion criteria:** capture shares only selected content; no credentials are copied; imports preserve provenance; publication never overwrites a newer remote revision; retries do not duplicate pages; actual deployment availability is checked before claiming success.

**Ownership rule:** one canonical owner per note. Assistant-owned pages can be exported; externally owned notes are read-only unless an explicit update operation targets them. Two-way automatic synchronization requires a separate conflict design.

## V5 — Personal development, habits, calmness, and movement

**Depends on:** useful coaching, flexible commissions, respectful directness settings, privacy controls, and a trustworthy history of adjusting plans.

Extend coaching beyond work while retaining clear owner-chosen goals:

- Habit goals with small actions, situational cues, obstacles, and realistic alternatives. The user can pause, replace, or drop a goal.
- Short calmness/reflection sessions, journaling prompts, and a place to examine a frustrating experience before choosing a response.
- Communication and confidence practice: rehearse a difficult conversation, reflect on assumptions, and try a concrete change. Frame desired behaviors in the user's words rather than labeling their personality as defective.
- Optional movement and fitness encouragement through self-chosen, achievable activities and a smaller fallback. A prompt like ten push-ups is offered only when appropriate to a goal the user selected; it must adapt to inability, pain, illness, recovery, or a request to stop. Coercive or medically personalized training is outside this feature.
- A warmer or blunter coach style chosen by the owner, with direct challenges tied to behavior/evidence. No humiliation, emotional pressure, or escalating demands to maintain engagement.
- Separate work and personal goal visibility. General wellbeing records do not automatically appear in work/interview contexts. Observation remains based on supplied information; there is no hidden surveillance of the laptop or body.
- Reflect on lapses and adjust the environment/action rather than accumulating debt or punishing a broken streak. Record progress through actual actions and user feedback.

This is general personal-development support, not diagnosis, treatment, or a claim that the assistant can remove negative emotions. Any later medical advice, sensor-derived fitness prescription, or clinical behavior would require a separately reviewed product scope.

**Promotion criteria:** the owner finds prompts helpful and controllable; preferences and pauses are respected; reminders/preparation do not disrupt work; missed actions produce useful adaptation; directness does not become coercion. Stop or revise an approach when the owner reports it is unhelpful.

## Coverage of all ten agreed capabilities

| Agreed capability | First useful form | Deeper version | Shared foundation |
| --- | --- | --- | --- |
| 1. Daily commissions with a reason | V1 time-bounded proposals and finish conditions | V2 evidence-informed selection; V5 optional personal habits | Goals, actions, local dates, attempts |
| 2. Remember unfinished business | V1 separate suggestions, commitments, open questions | V2 decision journal and smarter resurfacing | Provenance, state transitions |
| 3. Recognise mistakes and repair | V1 attempt feedback and one targeted repair | V2 repeated-pattern records and varied practice | Attempts, referenced difficulty |
| 4. Teach the assistant | V1 user explanations can be submitted as attempts | V2 structured teach-back and transfer checks | Prompts, rubrics, evidence |
| 5. Recover when plans fail | V1 reduce/defer/replace/drop through coaching | V2 obstacle patterns; V5 habit-specific support | Explicit transitions and corrected inferences |
| 6. Prepare between conversations | V1 durable user-requested note/research jobs | V2 proactive bounded preparation | Jobs, budgets, revision validity |
| 7. Return effortlessly | V1 bookmark and re-entry across devices | V2 tailored session preparation | Thread state, source links |
| 8. Protect session purpose | V1 workspace goal and short next-step bookmark | V2 intention, tangent parking, decision journal | Goals, thread references |
| 9. Encourage through actual progress | V1 completed actions and attempt evidence | V2 evidence-based retrospectives; V5 personal reflection | Evidence types, provenance |
| 10. Adjustable assistance depth | V1 detail/directness and hint/full-answer choices | V2 adaptive representation and explanation preferences | Settings, feedback |

## Additional candidates retained

| Candidate | Placement | Decision rule |
| --- | --- | --- |
| Thinking Partner | V2 | Ship when discussions can end in a useful decision/experiment with preserved assumptions |
| Workshop Partner | V2 | Ship a small, checked exercise chain before a general project-building agent |
| Scenario laboratories | V2+ | Add only with a static fallback and checked computational behavior |
| Readiness rehearsal | V3 | Requires calibrated rubrics and qualified evidence, not invented scores |
| Decision journal | V2 | Useful for project/learning choices; expand into personal choices only with chosen scope |
| Repair an earlier answer | V2 | Retain original and revision; help the user improve before supplying the rewrite |
| Browser page sharing | V4 | Prioritize when uploading/pasting is a demonstrated bottleneck |
| Web Notes publishing | V4 | Prioritize when internal library ownership and external destinations are clear |
| Personality/habit/calmness/fitness coaching | V5 | Extend only after the core coaching relationship is useful and controllable |

## Release and reprioritization method

At each version boundary, review a small set of real sessions and answer: did the capability solve a recurring problem, did the owner use its output, what did it cost, what failed, and what dependency is still missing? Correct reliability/usability failures before expanding autonomous workload.

Each version gets its own updated specification, implementation plan, acceptance set, and review before execution. Future versions are architectural intent, not detailed implementation promises. Promotion requires the outcomes above; passing a code test alone does not validate teaching quality or coaching usefulness.

V4 may move earlier when source transfer or note publication is the limiting friction. V3 may move earlier when an actual interview becomes the dominant goal. V5 remains opt-in and separate from work priorities. Record any reorder with its reason and revised dependencies rather than silently inflating V1.
