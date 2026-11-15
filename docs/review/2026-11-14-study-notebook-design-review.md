# Study Notebook design: independent builder check

Date: 14 November 2026.
Design: [Study Notebook](../superpowers/specs/2026-11-14-study-notebook-design.md).
Status: builder questions reconciled; owner approved the design on 14 November 2026.

A separate reviewer read the proposed design and inspected existing integration points.
The review asked what an engineer would still need answered before writing a build plan.
It was read-only and did not authorize implementation, paid evaluation or deployment.

The reviewer identified two material questions; other implementation choices were judged
sufficiently bounded for planning.

## 1. Existing assessment and polished-review acceptance

The existing ReviewPanel can request an assessment of a `my_note`, and polished-version
acceptance writes HTML/Markdown through the ordinary Library operation. That could bypass
the proposed canonical notebook document, or leave someone with a paid polished result
they cannot safely accept.

Resolution: keep this legacy workflow available for ordinary notes, but unavailable for
notebook-backed pages in the first release. Both UI and backend must reject new assessment
requests and polished acceptance for those pages before paid dispatch or mutation.
Historical reviews remain readable. Notebook Clean up/Organize/Check/Expand use their own
validated document patches. A future assessment adapter is separate work.

Validation added to the design: direct endpoint refusal, absent UI controls, no paid
dispatch or raw mutation, and continued assessment support for legacy notes.

## 2. Legacy notes inside a registered notebook folder

Treating all descendant `my_note` records as editable notebook pages contradicted the
requirement for explicit, non-destructive conversion of existing notes.

Resolution: only records with canonical notebook documents are editable notebook pages.
Legacy notes appear as labelled Library entries and retain their current reader/editor;
conversion creates a new notebook copy after preview and confirmation. Guides open in
their existing reader. Registering a populated folder or moving a legacy note into a
notebook never converts it implicitly.

Validation added to the design: populated-folder registration, legacy-note moves, clear
entry types and explicit conversion without changing the original.

## Limits

This is an implementability check, not a visual acceptance review or proof of live model
quality. Implementation planning, rendered editor review, regression tests and a bounded
live-quality evaluation have not been performed. The owner may change the resolved
defaults when reviewing the design.
