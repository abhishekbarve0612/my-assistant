# Author Self-Check

Date: 2026-10-22. Scope: documentation review, not an independent architectural approval or a software test result.

## Requirements checked

- The formal specification preserves learning and personal coaching as the first priority, independent explanations/research, concise assistance, and a persistent HTML notes library.
- All ten accepted capabilities have an explicit first useful form, later version, and shared dependency in the roadmap.
- Thinking Partner, Workshop Partner, simulations, readiness rehearsal, decision journaling, answer repair, browser sharing, and external publication remain assigned future scope.
- V5 explicitly includes opt-in habit, calmness, communication/confidence, and achievable movement encouragement. It extends the existing coach rather than require a second unrelated product.
- Versions have outcomes, dependencies, release/promotion criteria, and reprioritization rules. No calendar estimates are invented.
- V1 tasks own the specification's storage, identity, cost, job, conversation, library, ingestion, retrieval, coaching, evidence, UI, and recovery requirements.

## Consistency corrections made

- The formal Python adaptation decision explicitly supersedes the earlier Node-worker proposal; the exploratory document is labelled accordingly.
- The notes repositories' staged changes are acknowledged, so source commit IDs are not misrepresented as complete working-tree snapshots.
- Authentication sessions and spending-attribution StudySessions are distinct. Background work retains its originating session/day attribution.
- Library-tree revisions and note-content revisions are separate. Receipt replay is checked before stale revisions so a successful retry returns the original result.
- V1 safe shared-style reading and original standalone HTML downloads are distinguished; rich custom interactivity belongs to V2.
- Native tool calling is an explicit new adapter task, rather than assumed to exist in Chatty's text/JSON provider protocol.
- Unknown post-dispatch billing cannot be treated as a safe automatic retry or as zero usage.
- A blank project's test harness setup is included before the first new-behavior red/green test.
- Data and job ownership checks, stale result rejection, actual source references, and explicit action transitions have named validation tasks.

## Automated document checks

The final verification checks local Markdown links, balanced fenced blocks, unresolved placeholder markers, sequential Tasks 1–17, a Files/Interfaces block and at least five unchecked steps per task, versions V1–V5, and the ten-row agreed-capability map. Code spans are excluded from Markdown link parsing so generic type signatures are not mistaken for links.

These checks establish document structure and reference integrity. They do not establish that the proposed architecture is optimal or that future implementation tests will pass.

## Deliberately not performed

No application code copy, Git initialization/commit, dependency install, application test/build, live model evaluation, deployment, recurring automation, external note publication, or message to another agent was performed. No fresh review agent was spawned. The user requested their own independent review before implementation.

## Items for independent assessment

V1 scope size, the Python adaptation trade-off, cost-estimation support for chosen providers, safe HTML usability, source retrieval quality without embeddings, and the operational shape of a persistent phone-accessible backend remain meaningful review topics. Paid budget amounts and model selection remain explicit configuration choices; demo behavior is the safe initial path.

## Revision 2 note

After the independent review on 22 October 2026, the specification, roadmap, and V1 plan were revised (revision 1 is in `docs/archive/2026-10-22-pre-review/`). The plan now has sequential Tasks 1–22, each with a Files/Interfaces block and five unchecked steps. The checks above describe revision 1 and were not re-run as an automated script for revision 2.
