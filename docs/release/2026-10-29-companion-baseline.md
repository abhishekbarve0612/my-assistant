# Companion baseline — 29 October 2026

All inputs are synthetic. No live model evaluation, API spend, personal-data import or original-app write was performed. Frozen scenario set: evals/companion/scenarios.json (12 scenarios, six areas, separate mechanical checks and human questions).

## Observations

- Existing demo feel runner: 22/22 cases pass. Human questions remain live-only/pending.
- Existing extractive notes check: 12 sources, zero reported problems. Output retained in /tmp/companion-notes-baseline during this session; it contains only fixture material.
- Browser typecheck: passed.
- The first backend run loaded the developer's local dotenv and produced 127 failures/255 setup errors. A regression test reproduced dotenv contamination. Tests now ignore implicit dotenv; explicit settings tests can still pass their own _env_file.
- With isolated configuration, the restricted backend run passed 1,070 tests, skipped two, and could not start 20 local-network fixtures. The full run with local-server access passed: **1,090 passed, two skipped**, in 111.14 seconds, before product changes.
- Learn checks lack submitted-answer/hint linkage. Old right checks cannot establish independent performance; the regression belongs to A2/A4 rather than a test that merely inspects schema in A1.
- Memory edits retain derived child records; frozen memory-correct scenario tracks the next-turn requirement. C1 is being brought forward as an unconditional correctness foundation before A6 enablement.

## New scenario baseline

Stuck episode tracking, structured activities, per-variant assistance lineage, personal note overlays, interactive boards/missions, memory basis propagation and bounded coaching experiments: not_available as integrated workflows. Existing exercises, teacher marks, deterministic labs, basic memory CRUD and mentor practices are available foundations, not absent features.

Human usefulness, teaching correctness, burden of starting and unaided next-day performance are pending real-session assessment. Passing mechanical checks will not change those labels.
