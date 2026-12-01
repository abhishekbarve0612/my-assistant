# Versioned Product Roadmap

Date: 2026-10-22. Status: revision 2, after the owner's independent review (revision 1 is in `docs/archive/2026-10-22-pre-review/roadmap.md`). Versions express dependency and release order, not calendar estimates. [Formal specification](superpowers/specs/2026-10-22-personal-assistant-design.md) defines V1; [implementation plan](superpowers/plans/2026-10-22-v1-implementation.md) contains executable tasks for V1 only.

The user accepted the ten capabilities discussed in the brainstorm. This roadmap retains all ten and the later candidates. Deferring a capability means preserving its data/interface needs now and evaluating its deeper implementation at the assigned version; it does not mean removing it.

## Companion evolution — 31 October 2026 implementation update

The owner accepted seven further directions: bounded stuck help, varied activities, personal teaching overlays, consequential learning missions, gradually reduced assistance, habit/communication practice, and inspectable memory. The [approved design](superpowers/specs/2026-10-29-learning-companion-evolution-design.md) governs their implementation on `codex/companion-evolution`. The mechanical foundation and native interfaces are implemented; the independent correction review is accepted, while live quality and exhaustive browser acceptance remain open. All three new capability flags remain default-off.

Implemented workstreams, with separate acceptance gates:

1. [Adaptive learning and personal notes](superpowers/plans/2026-10-29-adaptive-learning-and-notes.md): synthetic baseline, evidence/correction foundations, activities, stuck help, assistance suggestions and exact-revision overlays.
2. [Drawing and missions](superpowers/plans/2026-10-29-visual-tutoring-and-missions.md): structured teaching boards and three checked mission families, with local interaction and resumable work.
3. [Memory and personal coaching](superpowers/plans/2026-10-29-memory-and-personal-coaching.md): richer memory provenance, cue-based habit experiments and communication rehearsals isolated from real personal actions. Memory correctness fixes may ship with the foundation work.

The [independent planning review](review/2026-10-29-learning-companion-evolution-review.md) records design corrections. The [mechanical evidence](release/2026-10-30-companion-mechanical-evidence.md), [whole-branch implementation review](review/2026-10-30-companion-whole-branch-review.md) and [delivery decisions](release/2026-10-30-companion-delivery-rulings.md) distinguish implementation from acceptance. Existing V1–V5 history below remains intact. Provider evaluations still require an explicit numeric USD cap; the owner's available Codex usage is not that cap. Live quality claims remain separate from demo/mechanical checks.

## Changes in revision 2

- V1 stays whole as specified (the owner declined splitting it) and gains: the Me mentor (onboarding, About me, routine nudges, small daily suggestions, reflection), study guides plus owner-written notes with marked review, live read-only source folders, personal to-dos, reminders with Google Calendar delivery, spaced recall items, a weekly check-in, grade disputes, a useful / not-useful signal, and voice input.
- V1 runs locally on the owner's Mac. Phone use becomes a small companion in V2.
- Interview practice (previously V3) moves to V2: no interview is imminent, but the owner wants to prepare early.
- Adaptive learning, workshops and thinking-partner work (previously V2) become V3.
- Web research in V1 uses the model provider's built-in web search and fetch tools; a Brave adapter and hand-built research fetcher move to V4.
- First-form habit, calmness, routine and movement encouragement moves from V5 into V1's mentor. V5 keeps the deeper personal-development work.

## V1 — Learning and personal mentor on the Mac

**Outcome:** study from existing notes and new sources, write and improve your own notes, practise, choose achievable work, keep a healthy daily routine, get reminded at the right moments, and return to it all without reconstructing context.

Deliver:

- Independent Chatty-derived foundation (allowlisted modules only), local loopback use without a passphrase (login when bound beyond loopback), persistent workspace/thread history, Tutor/Coach/Mentor roles, directness/detail/language settings, a working demo provider, and one live tool-capable provider with prompt caching and two model tiers.
- Onboarding and an editable About me profile (work hours and location, routine anchors, weekly availability, goals, style, topics to avoid). Inferences are proposed, never stored silently.
- Internal nested library with two document kinds: assistant-written study guides and owner-written notes. Note review with anchored red/amber/blue/green marks, an optional polished version that keeps the original, and disputable marks. Stable links, revisions, safe previews, history, trash, and recovery.
- Live read-only source folders (Web Notes library first) with change detection, plus HTML/text and digital-PDF upload; multi-source full-text retrieval with working source references. General explanation is allowed beyond supplied context.
- Web search/fetch through the provider's built-in tools when configured; saving a public URL as a source through the app's bounded fetcher. Every model/tool step is accounted for; direct conversation does not require a separate planning call.
- Goals, suggestions, commitments, personal to-dos, unresolved questions, daily commission proposals sized from a weekly availability pattern, smaller versions, explicit action transitions, and a weekly check-in.
- Recall items with growing intervals filling the daily review slot; attempt capture, basic feedback with visible rubric and disputes, and one repair exercise; evidence types distinguish self-report, submitted work, rubric review, and executed checks.
- Me mentor: routine nudges, small opt-in daily suggestions with smaller versions, reflection sessions, and the stated guardrails (not a therapist, crisis care, personal records kept out of learning context, no guilt).
- Reminders: deterministic scheduling, quiet hours, a daily cap, snooze/skip, a catch-up card after sleep, in-app and optional browser notifications, and opt-in Google Calendar delivery to a dedicated "Assistant" calendar (which also reaches the phone).
- Session bookmarks written at session close and re-entry, provenance, deletion/export, durable queued work, and a useful / not-useful signal.
- Laptop-first Today/Workspace/Library/Me/Settings views with one inbox for assistant-filed items; clear errors, preserved drafts, voice input, stopping and reconnecting without duplicate paid work.

Exclude from this release: phone companion, hosted access, automatic Web Notes writes, browser extension, Gmail access, arbitrary desktop access, interview simulations, code execution sandbox, rich interactive generated JavaScript, medical or fitness programming, graph database, and routinely parallel model agents.

**Release gate:** pass the formal V1 acceptance cases and deterministic test suite, verify laptop layouts, restore a backup successfully, and complete an owner-reviewed live-provider sample with known total costs. Credentials, model choices and the daily cap are configuration, not defaults that permit unpriced calls.

**Decision after use:** inspect whether commissions are realistic, note reviews catch real mistakes, recall items are worth answering, nudges help rather than annoy, bookmarks reduce restart effort, and study guides get read. Improve friction before adding more capability.

## V2 — Interview practice and the phone companion

**Depends on:** stable V1 attempts, rubrics, disputes, recall items, and Today data.

Deliver:

- Interviewer sessions for DSA, OOP, LLD, HLD, system design, debugging, and software-engineering trade-offs.
- Explicit topic, level, timebox, hints policy, and rubric. The user can request interviewer, practice-with-help, or retrospective behavior.
- System-design clarification and trade-off assessment; LLD/OOP modeling exercises; DSA reasoning and boundary-case review.
- Delayed feedback when simulating an interview, with an explicit exit into tutoring when requested. Do not leak a reference solution prematurely by default.
- Readiness rehearsal grounded in recent attempts, plus targeted commissions for gaps. Show evidence and uncertainty instead of predicting hiring outcomes.
- A question bank with provenance/version information and checked reference material; avoid blindly accepting model-generated questions or rubrics.
- Optional whiteboard/code workspace only if submission-based practice is insufficient and execution/isolation requirements have been reviewed.
- **Phone companion:** a minimal installable phone view with push notifications and reminders, today's commissions and to-dos with their status (mark done, snooze, shrink), and a short daily summary. It needs the app reachable from the phone: either a private network to the Mac (for example Tailscale) or a small hosted backend, decided at the start of V2. A Telegram reminder channel is an alternative through the same reminder port.

**Promotion criteria:** rubrics distinguish explanation, correctness, trade-offs, and assistance used; a calibration set produces useful feedback; interview sessions genuinely differ from ordinary chat; weaknesses lead back to specific material and practice without inflating certainty. The phone companion never exposes the app without login and never shows personal (Me) records on a lock screen.

## V3 — Adaptive learning, workshops, and better thinking

**Depends on:** stable V1 attempts, recall items, source locations, note revisions and reviews, goals, and bookmarks.

Deliver in separate small slices:

1. A revisable misconception record linked to multiple attempts and note-review marks; targeted repairs and teach-back.
2. Adaptive recall scheduling and varied application exercises, building on V1's fixed-interval recall items. Selection accounts for evidence and recent practice rather than fabricated mastery percentages.
3. Workshop Partner: progressive small projects, acceptance checks, hint levels, review, and useful next increments. Start with submissions and rubrics; add isolated code execution only under a separate sandbox design and resource limits.
4. Thinking Partner: assumptions, alternatives, practical experiments, perspective switching, and a decision journal. Multiple perspectives are not described as independent verification merely because a model produced them.
5. Session intention, tangent parking, adjustable assistance depth, and explanation preferences from explicit feedback.
6. Bounded proactive preparation linked to a real goal: next exercise, better reference, source comparison, or study guide. Quiet completion cards show useful results. No continuous research loop is assumed.
7. Optional OCR, local embeddings, hybrid retrieval, and conditional reranking, each introduced only if an evaluation identifies a gap.
8. Interactive learning pages and scenario laboratories, using an isolated renderer and explicitly bounded compute/network permissions. Preserve a static readable version.
9. Evidence-based retrospectives showing concrete improvement and plan changes, extending the weekly check-in, with owner control over frequency.
10. An optional coach or mentor character voice chosen from a short list, layered on the directness setting; evidence rules stay the same.

**Promotion criteria:** generated exercises have checked expected answers/rubrics; source references remain resolvable across revisions; reviewed examples demonstrate useful feedback; scheduling remains explainable and adjustable; queued preparation stops when inputs/goals become obsolete. Compare retrieval quality, latency, memory use, and cost with the V1 baseline before adding heavy dependencies.

**Hold/defer rule:** if varied practice or proactive preparation is repetitive, expensive, or frequently ignored, revise selection and workload before expanding it.

## V4 — Browser study context, integrations, and optional Web Notes publishing

**Depends on:** trusted V1 note/revision APIs and V3 ingestion/preparation behavior. This version may be promoted ahead of V3 if manual source transfer becomes the dominant friction.

Deliver:

- A user-invoked browser extension (or a simpler local bookmarklet first) for selected text or readable page content, with URL/title/section metadata and a capture preview.
- Captured content can come from many pages already rendered after login; support is tested per target site. No promise of accessing every embedded player, protected frame, or video-only course.
- A Brave Search adapter and the app's own research fetcher, for provider-independent research.
- Optional read-only Gmail access for reminders such as bill due dates, opt-in and limited to what the owner selects.
- A destination adapter for Web Notes: create/update a page, map folder hierarchy, keep destination IDs/revisions, and return confirmed links.
- An authenticated local bridge or hosted API suitable for the deployment; do not remove the existing development-only guard to expose it publicly.
- Explicit publication settings per destination/folder, duplicate-safe retries, conflict recovery, and separate saved/pushed/deployed/live states.
- Optional MCP adapters where a supported connector reduces custom integration work. Internal services remain usable without MCP.

**Promotion criteria:** capture shares only selected content; no credentials are copied; imports preserve provenance; publication never overwrites a newer remote revision; retries do not duplicate pages; actual deployment availability is checked before claiming success; email access reads only what the owner selected.

**Ownership rule:** one canonical owner per note. The assistant's library is canonical; Web Notes is read as an archive. Assistant pages can be exported; externally owned notes are read-only unless an explicit update operation targets them. Two-way automatic synchronization requires a separate conflict design.

## V5 — Deeper personal development

**Depends on:** a useful V1 mentor, respected pauses and preferences, privacy controls, and a trustworthy history of adjusting plans.

V1 already provides routine nudges, small suggestions, reflection and the weekly check-in. V5 deepens them while retaining owner-chosen goals:

- Habit goals with situational cues, obstacles, and realistic alternatives (if–then planning). The user can pause, replace, or drop a goal.
- Communication and confidence practice: rehearse a difficult conversation, reflect on assumptions, and try a concrete change. Frame desired behaviors in the user's words rather than labeling their personality as defective.
- Richer calmness and journaling programmes, built on what V1 reflections showed to help.
- Movement encouragement that adapts across weeks to what the owner actually did, still self-chosen and never medically personalised.
- A warmer or blunter mentor style chosen by the owner, with direct challenges tied to behavior/evidence. No humiliation, emotional pressure, or escalating demands to maintain engagement.

This is general personal-development support, not diagnosis, treatment, or a claim that the assistant can remove negative emotions. Any later medical advice, sensor-derived fitness prescription, or clinical behavior would require a separately reviewed product scope.

**Promotion criteria:** the owner finds prompts helpful and controllable; preferences and pauses are respected; reminders do not disrupt work; missed actions produce useful adaptation; directness does not become coercion. Stop or revise an approach when the owner reports it is unhelpful.

## Coverage of all ten agreed capabilities

| Agreed capability | First useful form | Deeper version | Shared foundation |
| --- | --- | --- | --- |
| 1. Daily commissions with a reason | V1 time-bounded proposals, finish conditions, recall review slot, personal suggestions | V3 evidence-informed selection; V5 habit planning | Goals, actions, local dates, attempts, profile |
| 2. Remember unfinished business | V1 suggestions, commitments, to-dos, open questions, reminders | V3 decision journal and smarter resurfacing | Provenance, state transitions |
| 3. Recognise mistakes and repair | V1 note-review marks, attempt feedback and one targeted repair | V3 repeated-pattern records and varied practice | Attempts, review marks |
| 4. Teach the assistant | V1 owner-written notes reviewed by the assistant | V3 structured teach-back and transfer checks | Notes, rubrics, evidence |
| 5. Recover when plans fail | V1 reduce/defer/replace/drop, catch-up card, weekly check-in | V3 obstacle patterns; V5 habit-specific support | Explicit transitions and corrected inferences |
| 6. Prepare between conversations | V1 user-requested study-guide/research jobs | V3 proactive bounded preparation | Jobs, budgets, revision validity |
| 7. Return effortlessly | V1 bookmark and re-entry | V2 phone summary; V3 tailored session preparation | Thread state, source links |
| 8. Protect session purpose | V1 workspace goal and short next-step bookmark | V3 intention, tangent parking, decision journal | Goals, thread references |
| 9. Encourage through actual progress | V1 completed actions, attempt evidence, weekly check-in | V3 evidence-based retrospectives; V5 personal reflection | Evidence types, provenance |
| 10. Adjustable assistance depth | V1 detail/directness and hint/full-answer choices | V3 adaptive representation and explanation preferences | Settings, feedback |

## Additional candidates retained

| Candidate | Placement | Decision rule |
| --- | --- | --- |
| Readiness rehearsal | V2 | Requires calibrated rubrics and qualified evidence, not invented scores |
| Phone companion | V2 | Minimal: notifications, reminders, today's items and status, short summary |
| Thinking Partner | V3 | Ship when discussions can end in a useful decision/experiment with preserved assumptions |
| Workshop Partner | V3 | Ship a small, checked exercise chain before a general project-building agent |
| Scenario laboratories | V3+ | Add only with a static fallback and checked computational behavior |
| Decision journal | V3 | Useful for project/learning choices; expand into personal choices only with chosen scope |
| Repair an earlier answer | V3 | Retain original and revision; help the user improve before supplying the rewrite |
| Mentor character voice | V3 | Optional; never changes evidence or guardrail rules |
| Browser page sharing | V4 | Prioritize when uploading/pasting is a demonstrated bottleneck |
| Gmail read access | V4 | Optional, opt-in, only selected mail |
| Web Notes publishing | V4 | Prioritize when external destinations are clear |
| Communication/confidence practice | V5 | Extend only after the V1 mentor is useful and controllable |

## Study correspondence and sustainable check-ins — proposed follow-up

Status: owner-confirmed design revision; the [feature specification](superpowers/specs/2026-11-26-study-coach-design.md),
[implementation plan](superpowers/plans/2026-11-27-study-correspondence-implementation.md), and
[independent-review brief](review/2026-11-27-study-coach-correspondence-review-brief.md)
require independent review and owner implementation authorization. The committed Study Coach
prototype is not acceptance evidence and does not authorize further product-code work.

The proposed addition builds on the existing daily planner, evidence-based debrief,
Telegram check-ins, read-only Gmail integration, and owner-invoked browser capture:

- Keep subscriptions and study targets owner-entered. Use explicit capture to create a
  resource inventory, then permit a target-bound coach to reorder it or suggest a
  prerequisite with an explicit reason.
- Adapt daily recommendations to declared pace, selected target, recent learning evidence,
  and self-reported difficulty. Encourage sustainable consistency without streak pressure,
  automatic debt, diagnosis, or productivity-gated rest.
- Add morning/evening personalized Gmail correspondence to the verified owner address while
  retaining Telegram. Narrow, thread-matched replies may adapt the next plan; Gmail send
  and inbound correspondence require separate, explicit consent and safe handling.
- When repeated adjustments fail, ask for a replanning conversation, move to four weekly
  low-touch notes at most, then pause completely until the owner resumes.
- Protect study-plan data at rest across every persisted and derived copy, with a reviewed
  key/recovery and backup design.
- Keep scheduling on the local Mac. Delivery pauses while it sleeps; the wake catch-up rule
  must be approved and tested.

Exclude automatic subscription-site monitoring, stored course credentials/cookies, arbitrary
email recipients, general inbox automation, app-open triggers, and silent target expansion.
Promotion requires owner-reviewed course extraction, humane personalization evaluations,
privacy and restore tests, idempotent inbound/outbound email handling, bounded model spend,
and explicit handling of sleep-time missed delivery. Do not fold this into the historical V1
scope or claim exact-time delivery while the local worker is stopped.

## Release and reprioritization method

At each version boundary, review a small set of real sessions and answer: did the capability solve a recurring problem, did the owner use its output, what did it cost, what failed, and what dependency is still missing? Correct reliability/usability failures before expanding autonomous workload.

Each version gets its own updated specification, implementation plan, acceptance set, and review before execution. Future versions are architectural intent, not detailed implementation promises. Promotion requires the outcomes above; passing a code test alone does not validate teaching quality or coaching usefulness.

V4 may move earlier when source transfer or note publication is the limiting friction. V2's phone companion may ship separately from interview practice if reminders on the phone become the main need. Record any reorder with its reason and revised dependencies rather than silently inflating a version.
