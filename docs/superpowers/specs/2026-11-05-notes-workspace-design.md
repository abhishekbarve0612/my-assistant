# Dedicated Notes workspace

The owner authorized implementation on 5 November 2026 after discussing a dedicated, resource-aware article creation flow. This extends the existing notes engine and library.

## Experience

Add **Notes** at `/notes` in Learning navigation. A workspace selector determines where sources and finished articles belong. The owner can describe a topic or desired explanation, paste text, add public URLs, upload supported files, or select existing sources. Text/files/URLs use existing ingestion services. Inputs and confirmed job identities survive navigation and refresh on this device.

**Review approach** queues preparation. With web research selected, preparation makes one configured app search and attempts at most three public pages, within the eight-source limit. Research augments supplied sources or establishes sources for a topic-only request. Show saved research sources and page failures. No source-less article is represented as researched; if nothing readable is obtained, return an actionable failure. Honor research settings and existing spending limits; no search on reads or refresh.

Preparation inspects bounded source excerpts and returns a short summary, proposed article approaches/outlines, prerequisites, source gaps and at most three consequential clarification questions. Each question includes a reason, recommended default and optional choices; responses are optional. The owner can accept the recommended approach, choose another, add instructions, or go back. Preparation does not generate an article. The demo fallback is explicitly labelled and does not pretend to understand the material.

**Generate article** consumes the stored preparation, chosen approach, answers, depth and instructions. It queues the shared notes engine. An article is saved as an ordinary assistant-authored study guide and opens through the canonical Library reader. Preserve the existing conversation entry points and owner-written notes. Success links to the article; generation failure retains the preparation and answers. Cancel and status refresh use the existing job API.

## Explanation behavior

New workspace articles use an adaptive editorial brief. It states the purpose, chosen outline, prerequisite coverage, relationships to explain, answers and source gaps. Writers receive relevant original source passages as well as extracted points, within explicit context bounds. No prompt claims the writer read an entire source when it received excerpts.

Article mode permits zero flashcards/revision points and no per-section quiz. Interview material appears only when useful to the requested purpose. Diagrams, labelled connections, comparisons, examples and analogies remain existing validated blocks, selected for explanatory value. Keep qualifications, disagreements and source references. Previously saved content and legacy notes behavior remain compatible. Existing saved notes are context, not proof of understanding.

## Reliability and boundaries

- Reuse authenticated owner/workspace services, immutable library revisions, structured policy calls, budget reservations, public fetcher and durable jobs.
- Persist preparations as job results; no new storage or personal-memory channel.
- Snapshot source revisions after research. Recheck them before generation and atomically at publication. Missing, changed or inaccessible sources require a fresh preparation.
- Do not dispatch model calls, search, imports or generation on GET, page load or polling.
- A lost mutation response retains the original command and request ID; recovery replays that exact command. Do not automatically resend paid work. A conflicting browser tab cannot replace a pending command.
- Authentication, rate-limit and router errors during replay retain the original identity. A refusal of a replay cannot establish that the original request never committed.
- An unconfirmed provider job can be explicitly set aside after acknowledgement. Keep its ID and research report under Earlier requests; allow return to material/approach without automatically retrying it or claiming its cost was reconciled. Preserve these receipts when starting another article.
- Cancellation stops further research/page/model dispatch between stages. Partial imports remain legitimate sources and are reported, not silently deleted.
- Persist research progress after each attempted page, including when cancellation arrives during that page's fetch. A failed/cancelled preparation exposes the retained imports and failures after refresh.
- Keep the reader's inert HTML isolation. Arbitrary generated JavaScript and generated video are outside this change.
- Match existing theme tokens, typography, native controls, 44px targets and responsive layouts. Use natural page scrolling and visible keyboard focus.

## Acceptance

Exercise source-based and topic-research flows, optional questions/defaults, source gaps, failed pages, disabled research, stale/deleted/cross-owner inputs, idempotent queueing, refresh recovery, cancellation and final library publication. Use scripted models/search; live provider costs require a separately supplied evaluation cap. Inspect the rendered flow at desktop and phone widths when a browser runtime is available.
