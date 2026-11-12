# Scratchpad and Letters in Inbox

Date: 12 November 2026.
Superseded by `2026-11-12-letters-design.md` (revision 2); kept for reference.
Status: proposed design for owner review; the owner selected Letters inside Inbox.
This document does not authorize implementation, live model spending, or installation.
An independent builder-readiness check on 12 November found no important unanswered
planning questions. This checks completeness of the proposal, not owner approval or
implementation correctness.

## Intent

Give the owner a plain place to write anything and send it to an assistant that reads
thoughtfully and responds. Writing can be joyful, sad, proud, observational, exploratory,
practical, or incoherent. It need not describe a problem or request an output.

The response is the primary outcome. Useful next steps may emerge, but neither an action
nor a transformation is required. The owner can reply a few times, use a proposal, or
wrap up an exchange simply because they feel heard or understood.

The scratchpad is the composition surface for a fresh letter. Inbox is the home for
sent letters, assistant replies, follow-ups, and completed correspondence.

## Decisions and proposals

### Explicit owner decisions

- A simple, plain, distraction-free scratchpad with ordinary typing, pasting, and Wispr
  Flow input. Add no speech recognition, recording, speech synthesis, or voice service.
- Explicitly send writing to the LLM without first classifying it or requesting help.
- Let the LLM respond appropriately and prepare useful possibilities from the content.
  Tasks, agendas, and session preparation are examples, not an exhaustive taxonomy.
- Limited reply-to-reply correspondence is useful. Keep it separate from fresh scratchpad
  composition and provide an explicit way to wrap up.
- Place Letters inside the existing Inbox, as recommended and selected by the owner.
- Borrow suitable writing/UI refinements from Quill; omit its fiction-specific studio.

### Recommended defaults in this design, awaiting approval

- Use **Send** on the scratchpad and **Reply** within a letter. No analysis on typing,
  pause, autosave, opening, or reading.
- One active scratchpad draft per device, with recovery; multiple independent letters
  can be awaiting replies. Subjects are optional and editable.
- Inbox has an identifiable Letters section with **Ongoing** and **Wrapped up** views.
  Keep the current notifications and suggestions reachable in the same Inbox.
- **Wrap up** archives correspondence and is reversible through **Reopen**. No generated
  summary is required to finish. Wrapping up never completes linked tasks.
- First release prepares text, tasks, and session briefs. It supports actual personal
  task creation and explicit handoff to Talk as described below; it does not claim every
  proposed activity has a runnable specialist workflow.
- Keep personal letters out of automatic memory extraction and learning retrieval.

## Approaches

1. **Letters inside Inbox — selected.** Fits the owner's correspondence metaphor and
   avoids adding a separate destination for replies. Requires clear separation from
   notifications and independent unread accounting.
2. **Separate Letters area, with reply notifications in Inbox.** Easier separation of
   correspondence from actionable alerts, but introduces another navigation destination.
3. **Extend the existing Talk thread only.** Reuses more of today's UI, but merges fresh
   letters with unrelated conversation and loses the scratchpad/letter distinction.
   Rejected as the primary product model.

## Writing and sending

The scratchpad opens to the current unsent draft or an empty page. No required title,
workspace, category, mood, audience, or goal. Use the Assistant's established typography
and themes; borrow Quill's comfortable editing, quiet controls, recovery, and stable
caret/scroll behavior. Focus removes both web and native application headers, including
the Mac wrapper, and has a discoverable exit. Keep Enter as a newline; use a visible Send
button and Command-Enter shortcut. Wispr inserts text through ordinary OS input.

Writing is saved without a model call. Keep a local recovery copy and checkpoint drafts
to the app's normal durable storage, included in backups. Show saving, saved, and failed
states truthfully. Losing backend connectivity must preserve the draft and allow further
local writing; sending waits for connectivity. No account or cloud-sync system is added.

On Send, snapshot the exact text under one stable request identity. The backend atomically
saves a new letter, its first owner message, and durable reply work. Only a confirmed
receipt permits clearing that exact draft. An ambiguous response offers **Check send**
and an explicit retry of the same request; it never silently creates a second letter.
Clearing an acknowledged draft must preserve edits made after its submitted snapshot.

After acknowledgement, remain on the fresh scratchpad with a quiet **View letter** link.
The owner may write another letter while the first reply is prepared. Pending letters
are visible in Inbox before generation completes. A generation failure never removes
the submitted writing. Returning to the scratchpad never opens an old letter's reply box.

## Correspondence and lifecycle

Each letter has a stable link and an ordered, immutable record of sent owner messages
and completed assistant replies. Preserve original text; changing a sent thought means
replying with a correction. An optional subject defaults to a short first-line excerpt,
without a separate model call. Preserve line breaks and render all model text inertly.

Permit one pending assistant response per letter. While it runs, the owner can compose
and recover a follow-up draft, but sending another reply waits until the prior response
finishes or is explicitly cancelled/resolved. Avoid arbitrary reply-count limits; this
is a deliberately small correspondence interface without role selectors, study controls,
voice buttons, or chat-management machinery. Limit long conversations by real model
context capacity, with a clear notice instead of silently dropping earlier messages.

Assistant replies become unread when published, even if the owner read the letter while
it was pending. Reading records the latest displayed assistant-message sequence; a
concurrently arriving response remains unread. Count one unread letter in the Inbox badge,
not every message or every proposal. Keep existing notification counts independent and
do not let a failed letter fetch hide other Inbox content.

Wrap up is available once pending generation has finished or been cancelled/resolved.
It moves the letter out of Ongoing, preserves all messages and proposals, and does not
create a model call. Reopen restores reply capability. Starting a fresh letter never
reopens or appends to the previous one. Accepted tasks and saved artifacts retain their
own lifecycle whether the source letter is wrapped up, reopened, or deleted.

## How the assistant responds

Use a dedicated letter-response policy. Read the content as correspondence, not a
productivity assessment, an automatic therapy intake, or a request to fix the writer.
Respond naturally to celebration, grief, ordinary logs, ideas, ambiguity, and requests.
Reflect uncertainty honestly. Questions and practical advice should be relevant rather
than compulsory. Respect the existing care guidance without diagnosing emotions or
presenting a supportive conversation as professional treatment.

The model receives this letter's correspondence and relevant owner-selected delivery
preferences. Do not implicitly attach other letters, Talk history, learning workspaces,
personal reflections, or stored memories. A future explicit context-selection feature
may expand this; it is outside the first release. A new letter starts independently.

Return one structured result containing a natural-language response plus zero or more
optional proposals. A small maximum, recommended as three proposals, bounds output;
zero is a complete valid result. The model must not force each letter into a fixed
intent label. Descriptions and proposed outcomes can be open-ended; executable buttons
must correspond to capabilities that the app actually implements.

## Proposals and explicit actions

Keep proposals attached to the exact assistant reply and its source owner-message
boundary. They remain suggestions until the owner explicitly uses them. Later replies
do not silently mutate an earlier proposal. Duplicate clicks, retries, and concurrent
tabs must resolve to the same resulting task or artifact.

First-release destinations:

- **Prepared writing:** a clearer rendering, agenda, decision outline, questions, or other
  useful document. Show it without replacing the original; allow Copy, export as Markdown,
  and Keep with letter. Retain the prepared text as a versioned letter artifact rather
  than silently putting private content into a learning library.
- **Personal task:** show the proposed title, reason, estimated effort if known, and
  completion condition for review. An explicit Add task creates one accepted personal
  action through the existing coaching service. Unknown effort/date stays unset or is
  requested when required by that service; the model must not invent it merely to pass
  validation. Task creation does not automatically schedule a reminder or fill a learning
  daily plan. Link the task back to its letter and offer its existing task destination.
- **Session preparation:** retain an editable brief describing the proposed purpose,
  useful starting context, questions, and optional agenda. **Open in Talk** carries only
  the owner-reviewed brief into a recoverable Talk composer draft; it does not send it,
  create a model reply, overwrite an existing draft, or import the full private letter.
  If Talk already has a draft, offer a separate copied brief or explicit draft replacement
  with recovery. Dedicated learning/practice workflows keep their current prerequisites;
  unsupported session kinds remain clearly labeled prepared briefs with Copy available.
- **Other possibilities:** allow a useful described suggestion or prepared text without
  fabricating an executable action. No generic model-driven automation endpoint.

Action execution and correspondence are distinct. Adding a task or opening a brief must
not send another letter or close the correspondence. Nothing is externally emailed,
published, calendared, or sent to another person by this feature.

## Integration and persistence

Use the existing Python/FastAPI/SQLite backend, durable worker, ModelPort, budget admission,
and React client. This is an additive Letters module, not an embedded Next.js application
or a second server. Quill at `/Users/abhishekbarve/my-projects/writer` remains a read-only
reference. Do not copy its browser-only project store, Gemini-only endpoint, story model,
cloud-sync setup, appearance system, or keyboard shortcuts wholesale.

Persist owner-scoped letters, messages, generation records, drafts, proposals, artifacts,
read watermarks, and handoff receipts in the normal app database. All writes use stable
request identities and appropriate expected revisions. Keep letter state and unread state
separate. A reply job is bound to an immutable input-message boundary and generation ID;
publication checks owner, deletion, cancellation, and that generation before committing.

Letter messages are not ordinary Talk/Telegram messages and do not join the existing
canonical personal thread. This matters because `WorkspaceService._personal` selects a
canonical mentor thread; adding letter threads there would risk routing unrelated input
to the wrong exchange. Reuse conversation primitives where useful without changing this
routing contract or enabling ordinary mentor tools during letter generation.

Reuse ModelPort structured generation with no tools or provider web research. Use the
configured conversation model, pinned for the request; no separate intent-classifier or
title-generation call. Attribute all replies to a per-letter spending session under the
existing owner session/day limits, and show the selected model. Model setup and spending
admission failures leave writing intact and expose the existing Settings destination.
Demo mode is explicitly labeled and must not claim to have understood emotions or meaning.

Use the durable queue's cancellation, lease, usage reconciliation, and uncertain-dispatch
rules. Never automatically repeat an ambiguously dispatched paid call. A malformed model
result is a visible failed response with recoverable input; any retry is explicit and
subject to budget admission. Do not reissue generation when merely reopening Inbox.

Extend normal data export, backup/restore, and deletion to include letter content, drafts,
artifacts, receipts, and generation metadata. Provide recoverable archive through Wrap up
and explicit deletion through existing data-control conventions. Deletion cancels pending
jobs and removes unpublished results. Retained accepted tasks have unavailable source
links after deletion; do not cascade-delete independently accepted work. No letter text
is emitted into ordinary logs or generic notifications. Memory and audit pipelines must
not ingest this new private domain by default.

## Boundaries of the first release

Include the plain scratchpad; durable send/recovery; thoughtful replies; simple follow-ups;
Inbox unread letters and history; wrap/reopen; the proposal destinations above; backup,
export, deletion, and Mac packaging/visual verification.

Exclude voice features, email accounts or external mail delivery, attachments, automatic
background interpretation, cross-letter analysis, automatic memory creation, streaks,
mood scores, writing targets, novel-writing organization, and a universal action engine.
Continue to allow arbitrary meaning and useful output within those capability boundaries.

## Acceptance evidence required

1. Happy, sad, proud, neutral daily-log, ambiguous, and mixed-purpose examples receive
   appropriate responses without mandatory advice, diagnosis, task creation, or intent
   labels. Include an explicit correction such as “I only wanted to vent.”
2. A fresh scratchpad can send independent letters while older ones are pending. All
   typing survives ordinary navigation, app restart, connectivity failure, and uncertain
   send results. A late acknowledgement cannot erase newer writing.
3. Request replay and concurrent action clicks create one letter/reply/task/artifact.
   Reading, typing, wrapping up, and opening Inbox make no model calls.
4. Reply drafts survive navigation; pending generations, model/setup failures, cancellation,
   context limits, and uncertain billing are accurately represented and recoverable.
5. Unread watermarks handle a reply arriving while a letter is open, multiple tabs,
   wrap/reopen, and refresh. Letter failures leave other Inbox items and counts usable.
6. Proposals are optional; reviewing a proposal performs no action. A prepared session
   reaches Talk as an unsent, reviewable draft and preserves any existing writing.
7. Owner isolation, absence of default memory/retrieval/audit ingestion, deletion during
   generation, unavailable source links, and backup/export/restore are covered.
8. Browser and actual native Mac checks demonstrate distraction-free composition, newline
   behavior, Wispr-compatible ordinary input, keyboard access, responsive Inbox/letter
   views, and no native header in Focus. A successful package build alone is insufficient.
9. Run deterministic/fake-provider checks without paid calls. Any later live qualitative
   evaluation requires a separate explicit spending cap and records its limitations.

## Left to implementation planning

Exact table names, route names, component decomposition, save debounce, limits within
established app conventions, and structured schema details may be settled during planning.
They must preserve the product and recovery contracts above. Inbox and scratchpad visual
layouts should be shown for review before UI implementation; no mockup is approved yet.

Once this design is approved, prepare the implementation plan and its independent checks.
Do not infer implementation approval from the earlier choice of Inbox placement alone.
