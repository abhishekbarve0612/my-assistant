# B3 learning mission implementation review

Date: 2026-10-30. Reviewer: independent mission review agent, separate from the mission implementer.

## Verdict

**Ready for the B3 backend checkpoint after the corrections verified below. No unresolved Critical or Important findings.** The three frozen version-1 mission files are approved for this bounded authored catalog. This is content and implementation review, not evidence of learning benefit or approval of the unreviewed mission UI.

The implementer may update `tests/fixtures/companion/mission_review.json:5` from pending to approved, citing this report and the hashes below. JSON validity alone was not used as content approval. The reviewer made no implementation or fixture edits.

## Scope and evidence

Reviewed plan B3, design §7.2, mission models/catalog/routes/schema/service, every authored choice and assessment, review fixture, mission tests, and the direct ActivityService, application, migration, lifecycle and receipt integrations. CodeGraph tools were unavailable in this review session; targeted file reads were used without building an index.

Validation used disposable synthetic data with environment-file loading disabled by the test harness:

- `tests/test_learning_missions.py tests/test_labs.py tests/test_learning_activity_evidence.py tests/test_data_lifecycle.py`: **65 passed** before the final debrief test was added.
- Final mission tests plus two independent scratch tests in `/tmp/test_b3_independent_review.py`: **27 passed** after the final content and debrief corrections. The scratch tests verify solution exposure survives a new application instance and a three-day delay, and that paused/ended missions reject a submitted child's late attachment without recording an attempt attachment.
- No provider calls, personal data, network-backed URL ingestion tests, full suite, staging or commits were used. Public documentation was read to verify factual claims.

## Findings resolved during review

1. **Important — opening material cued the supposedly unaided assessment.** The original design opening named atomic inventory updates, and the challenge opening supplied the state-changing/safe distinction. Because choices are public before the activity is created, those cues were outside ActivityService's hint ledger and could still produce independent evidence. The final design choices now concern only the description read path (`content/design-under-constraints-v1.json:31,37`); challenge choices now concern checking the claim (`content/challenge-the-explanation-v1.json:31,37`). The challenge assessment prompt also no longer supplies the elimination rule “without promising security” (`:50`). The service assessment introduces a fresh trace (`content/service-investigation-v1.json:47`). Re-reading all opening choices, consequences, situations and prompts found no supplied answer to the following checked distinction. These remain simple recognition tasks, not proof of general competence.
2. **Important — a static debrief asserted a learner gap after a correct answer.** All content debriefs now describe the focus of the check (`content/*-v1.json:98`). `service.py:308` only produces a bounded `supported_gap` when the saved assessment outcome is wrong; correct answers do not fabricate a weakness. The final regression test covers both cases.
3. **Minor — factual assumptions were underspecified or stale.** The design assessment now explicitly uses PostgreSQL Read Committed (`content/design-under-constraints-v1.json:47`), avoiding a blanket claim about read/write transactions at every isolation level. The service assumption now distinguishes its initial observation from its later trace (`content/service-investigation-v1.json:13`). The review fixture matches these assumptions.

## Content review and limitations

- **Service investigation:** the initial deployment timing and later database wait are observations, not established root causes. Buffer loss is explicitly a fictional system assumption; recovery is not asserted, and emergency mitigation is acknowledged. This matches the observation/hypothesis/test distinction and correlation caution in [Google SRE, Effective Troubleshooting](https://sre.google/sre-book/effective-troubleshooting/). No service or measured incident was used.
- **Design under constraints:** the answer assumes one authoritative stock row, a conditional decrement checking remaining quantity, purchase acceptance only after a successful committed write, and PostgreSQL Read Committed coordination. [PostgreSQL 18, Transaction Isolation](https://www.postgresql.org/docs/18/transaction-iso.html) describes waiting on concurrent row updates and re-evaluating the WHERE condition. This supports the narrow stock constraint; it does not establish payment safety, reservation expiry, retry/idempotency handling, multi-database consistency, or performance. No SQL benchmark or production implementation was executed.
- **Challenge the explanation:** the flawed material is labeled before interaction. GET's defined semantics do not authorize a state-changing purchase, and choosing POST is not a security or duplicate-prevention guarantee. Reviewed [MDN GET](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Methods/GET) and the primary [HTTP Semantics specification, §9.2.1](https://httpwg.org/specs/rfc9110.html#safe.methods). Server side effects and noncompliant implementations remain possible; no payment was executed.

All missions have three checkpoints, bounded fictional consequences for both opening branches and both next-step branches, one checked recognition activity, and a debrief. The next-step choice records an intention; it does not launch or claim completion of another task. There are no numeric simulation claims requiring lab arithmetic.

## Implementation conclusions

- Run creation saves the complete validated catalog snapshot (`service.py:46`); advancement reads that snapshot (`:117`), rather than reloading mutable catalog content. Public projection uses only current checkpoint fields and traversed history (`:279–301`); private answers/hints/rubrics remain governed by ActivityService, and future outcomes are omitted.
- Child creation, checkpoint binding and progression share one receipt transaction (`service.py:225–253`). Attachment requires the exact run, checkpoint, activity, owner, workspace and thread and rejects Learn-session activities (`:145–176`). Unique database constraints prevent reusing child activities/attempt attachments.
- Revision and lifecycle gates reject stale, paused and ended progression (`service.py:101–116`); request replay returns its original committed result without another child or attempt. A paused mission does not erase its independently saved child activity; its mission callback remains blocked until resumed.
- Canonical family/variant identities delegate exposure tracking to ActivityService. Hints, revealed solutions and post-submission answers persist across fresh runs and days; the independent restart test confirmed durable solution exposure. Choice completion does not create a mastery score or execution-checked evidence.
- The authored choices and three choice-based assessments are deterministic and require no generated code or provider loop. Source invalidation removes snapshots, history, events, bindings and cached mission receipts (`service.py:321–353`); owner export, backup/restore and workspace deletion are covered by the focused tests.

## Frozen reviewed content

SHA-256 of final content:

| File in `src/assistant/learning/missions/content/` | SHA-256 |
| --- | --- |
| `service-investigation-v1.json` | `ef3c5f1185b35108cc0bb058536d30fe5eb99f4ff02e64b688439b14ba6057ae` |
| `design-under-constraints-v1.json` | `6e85e18155d4edb415f90ad73edacd80cc31536c846318315538064ac244a005` |
| `challenge-the-explanation-v1.json` | `ca823caf856772cb82a4beebb0b33546fbf2b46d05a8e6a422d3d60ed646a6a3` |

Future substantive catalog changes need fresh content review and a new catalog version for shipped content. Live teaching quality, retention, real-world transfer, UI accessibility and browser behavior were outside this backend review.
