# Independent architecture review: study correspondence

Date: 27 November 2026. A separate reviewer inspected the design, plan, and relevant
prototype and shared services without editing files or accessing live services.

**Verdict: needs architectural revision.** Autonomous daily selection is compatible with
the existing planner; acceptance of each task is not needed.

1. The coach vault duplicates sources, milestones and check-ins, while shared blobs and
   backups are not encrypted. A vault-only change cannot meet the stated protection
   boundary. Specify database, blobs, indexes, temporary files, backups, key recovery,
   locked behavior, migration and deletion before coding. See `study_coach/vault.py`,
   `library/blobs.py`, and `docs/operations/backup-restore.md`.
2. `DailyPlanner` already supports suggested actions without acceptance. Its rebuild can
   discard suggestions unless they are resupplied. Bind suggestions to direction and
   source revisions, retain them until superseded, and bind evening messages to what was
   actually sent; keep self-report separate from evidence. See `coaching/daily.py`.
3. Prototype captures have no canonical source revisions and tracks lack workspace binding.
   Migration needs stable ID mappings, workspace assignment, replay safety, preserved
   check-ins and delivery identity, a single writer, and deletion rules that preserve
   shared sources and accepted actions. See `study_coach/service.py`.
4. The current Gmail port fetches full bodies and the general scanner extracts content.
   Design metadata-first routing before body fetch, account and provider thread binding,
   sent-message ancestry, validated body handling, bounded retention and replay prevention.
   A subject or opaque key alone does not authenticate a sender. See `mail/gmail.py` and
   `mail/jobs.py`. Provider semantics and OAuth scope still require verification.
5. Outbound delivery needs durable application and provider identities, revision binding,
   atomic claims, a freshness check immediately before sending, and a conservative unknown
   outcome policy. Retaining message uniqueness must not depend on retaining body content.
   See `study_coach/email.py`, `study_coach/delivery.py`, and `study_coach/service.py`.

The reviewer recommends shared database encryption and authenticated encrypted blobs, but
this is a substantial application-wide migration and remains a proposed approach until its
feasibility and recovery consequences are resolved. Tests, provider behavior and live
delivery were not validated by this static review.
