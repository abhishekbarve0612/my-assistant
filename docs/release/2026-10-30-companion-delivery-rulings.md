# Companion delivery decisions — 30 October 2026

The owner approved the seven directions and implementation. These decisions preserve that scope; they do not authorize publishing, merging, provider spending or changes to the reference applications.

1. The managed worktree was initially outside writable roots. Work proceeded on `codex/companion-evolution` in the writable original checkout. When that checkout changed to separate voice work, its saved companion commits were restored in `/private/tmp/my-assistant-companion-resume`. No voice changes were reset. Cost: the app's original worktree attachment points at the earlier planning checkout; the feature branch is the authoritative saved implementation.
2. Dependencies are reused through local links and Python commands explicitly select this checkout's `src`; the UV cache is under `/tmp`. Cost: this temporary working folder depends on the installed local runtimes. The committed code and lockfiles remain sufficient for an ordinary fresh setup.
3. Plan task headings were normalized to `Task N: A1/B1/C1` for the execution tooling. Cost: none to behavior.
4. API additions use the existing authenticated `/api/v1` prefix. The design's shorter `/api` references were interpreted relative to existing registration. Cost: consumers must use the actual established versioned prefix.
5. Legacy Learn checks remain unverified. Their behavioral regression was placed with the evidence/Learn implementation instead of pretending an evidence service existed in the baseline. Cost: old historical records cannot demonstrate independence.
6. Memory correction was brought forward before the learning interface, with independent task review; habit and rehearsal work followed as separately reviewed tasks. Cost: implementation order differs from the document order, while preserving dependencies.
7. Teaching scenes can be authored fixtures or validated structured proposals through the existing budgeted conversation tool call. A separate background scene-generation job was not added. Stepping/marks/replay never dispatch a model. Cost: there is no standalone asynchronous “generate a scene” endpoint; a different scene is requested through the tutor conversation. No handwriting or vision grading is claimed.
8. Existing DESIGN.md themes and controls govern the interface. No paid design conversion was dispatched; the available design tool was inspected in dry-run mode only. Cost: no new externally generated visual concept accompanies these additive controls.
9. Erased receipt snapshots retain their payload hashes internally, but replay returns `not_found` instead of a success-shaped deletion marker. This avoids resource clients mistaking removed records for saved habits, workspaces or activities. Cost: deleted-resource retries receive HTTP 404 rather than the earlier draft companion contract's HTTP 200 marker.
10. Repository-wide Ruff still reports 60 findings in 12 files unchanged from the starting commit (DSA/debrief and related existing code/tests). Every companion-changed Python file passes. Those unrelated files were left untouched. Cost: the repository-wide lint gate remains open; it is not reported as passing.
11. New learning, visual and personal capabilities remain opt-in and default false; memory correctness/privacy repairs are unconditional. Cost: normal owner configuration must explicitly enable new capabilities after acceptance.
12. No live provider evaluation was run without a separately authorized numeric budget. Mechanical tests use synthetic data, deterministic paths and scripted model responses. Cost: teaching usefulness, coaching quality, real latency and actual live cost remain unassessed.

The fake browser API uses recorded real-backend shapes. Its mission explorer provides one recorded path and explicitly refuses uncaptured alternatives; the real backend's authored branches are covered separately. The production/demo backend is the authoritative source for rehearsal limits, exposure and deletion behavior.


## Additional rulings — 31 October 2026

13. The final fix helper hit an account usage limit before editing. The coordinator completed the single correction wave inline and retained independent scoped re-review. Cost: implementation did not get a separate implementer context, but independent verification/review was preserved.
14. Ordinary tutor prose during an open activity is treated as possible exposure rather than semantically guessing whether it disclosed the answer. Cost: an unrelated tutor reply can conservatively remove independent credit; actual work is still saved.
15. Only narrow reviewed topic-title mappings attach global starters to a lesson. Cost: broader or differently named topics get optional standalone practice until relevance is reviewed, rather than receiving unsupported topic progress.
16. Small-phone drawings retain readable labels through local panning and a text equivalent instead of shrinking the whole scene. Cost: larger scenes require local scrolling.
17. Browser evidence is reported as observed samples rather than all-theme/all-mission/maximum-scene certification. Cost: reduced-motion emulation, physical voice ownership and all combinations remain explicit acceptance work; measured 12-node samples are separately recorded in the browser follow-up, and flags stay opt-in.
18. The correction reviewer noted minor regression-title naming polish. It is deferred after the accepted correction wave to avoid unreviewed churn. Cost: a few test names still describe their former failure, while their assertions verify the corrected behavior.

The route and component-key corrections discovered in browser testing were included in the same correction wave before its single re-review verdict. The reviewer accepted the final runtime source at `f87215c`.

19. Browser continuation found duplicate mission child activity display after midpoint reload. The mission now owns that display, with a restored-state/advance regression. Cost: mission-linked attempts are read within their mission rather than repeated as standalone activity controls. This is a later browser acceptance follow-up to the accepted correction scope.
