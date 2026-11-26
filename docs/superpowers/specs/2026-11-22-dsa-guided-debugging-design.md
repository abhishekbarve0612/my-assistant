# DSA guided debugging from chat

22 November 2026 · Proposed design for My Assistant

## User flow

| Step | What the user sees | What the app does |
| --- | --- | --- |
| Pick a problem | **Practice a problem** beside the composer. Paste a statement, provide a LeetCode link or pick a recent coding problem the assistant proposed. Confirm the exact statement and language. | Reuse the existing problem service. A proposed problem appears as a card with **Start coding**. Remember which conversation it came from and resolve it to an existing or new DSA practice thread with a return link. |
| Work on it | **Open editor** on the problem card launches the current workbench with the statement, examples, starter code when available, and the saved Java or TypeScript draft. | Keep practice chat and editor on the same problem and submission history. Reopening restores the draft. The practice thread starts with a short prompt to work out an approach or begin coding. |
| Submit | **Review with AI** saves the code and shows a pending review, then a short status in chat and in the editor. | Reuse the grading policy, model selection, spending limits and background worker. Assess the exact submitted code by inspection. The chat card points to the review ID. |
| Investigate | “I found a likely edge-case failure. What input would you try, and what should your code return?” The next actions are **Try a case**, **Reveal a clue**, and **Edit code**. | Keep the predicted counterexample private. A written or dictated guess in the linked practice conversation and a guess entered on the card go through the same review flow. |
| Revise | Keep thinking, reveal the next piece voluntarily, or edit and submit a new draft. A successful guess gets one follow-up about the failure or fix. | Record each reveal and each guess in order. Keep earlier reviews attached to their submitted versions. Review a revision as a new submission. |

One active challenge at a time keeps the practice conversation clear. Starting from a general chat should feel like opening an activity from the conversation, with a return path and one shared practice record. Fresh Tutor sessions use guided debugging by default. Provide a **Show full review** action for direct feedback; it records exposure for the material displayed. Timed Interview has its own existing review rules.

### What appears on first review

| Finding | Initial feedback |
| --- | --- |
| A plausible counterexample | There is a likely failure on an input allowed by the problem. Ask for a candidate input and its expected behavior. |
| A case the model could not assess | Say which evidence is missing at a non-spoiling level. Invite a trace or a user-provided case. |
| A case the user did not discuss | Treat this as unexamined coverage. Ask the user to reason through their own example. |
| A likely syntax or complexity issue | Flag the class of issue and give its own opt-in detail. Ask for a failing input only if the model can give an actual predicted mismatch or reproduce the resource bound analytically. |
| No specific issue found | “I didn’t find a mismatch in the cases I reviewed.” Offer the report on request. |

The grader’s examples remain predictions by inspection. A predicted mismatch needs a valid input, a plausible trace of the submitted code, and an expected result justified by the statement. Judgment must handle any-valid-output and in-place problems. An uncertain or unexamined example stays distinct from a predicted failure.

## Reveal and guess behavior

| Action | Feedback and evidence |
| --- | --- |
| **Try a case** | Accept plain language or explicit input and expected output. A guess can be an input the grader never proposed. Check the input against the problem, trace the exact submitted code, and compare the predicted behavior with any valid expected result. |
| Valid counterexample | Credit the user for the input and any reasoning they independently supplied. If they found a different case, accept it. Explain the user’s own example and then ask what needs to change. The grader's separate stored case stays hidden until requested. |
| Guess that does not fail | Explain that the proposed input appears to pass, or clarify that the input is outside the constraints. Start with a question about the user's own trace. Offer a more specific nudge only when requested or through the reveal control. Keep the stored case and its answer available behind the reveal controls. |
| Guess with a valid input and a wrong expected output | Clarify or probe the output rule on that particular guess. Record a requirement clarification separately from a clue about which part of the code fails. Credit the input if it really breaks the submission, with the expected-output reasoning assessed separately. |
| **Reveal a clue** | Disclose a category or one code property to examine. Record that clue as seen before subsequent guesses. |
| **Reveal a failing input** | Show the exact input or a compact valid pattern when the input is too large to copy. Invite the user to predict both outputs. |
| **Reveal the trace** | Show expected behavior, predicted behavior, and the shortest trace or reasoning that explains the difference. Keep any fix hint optional so the user can still repair the code independently. |
| **Edit and resubmit** | Evaluate the new code version. Preserve what was seen for the same underlying issue across submissions. Scope each counterexample and guess to the submission that was reviewed. |

For example, suppose a solution for Max Consecutive Ones updates the best run only when it sees a zero. The initial reply asks the user for a candidate. The user tries `[1,0,1]`; it still returns `1`, so the tutor can ask them to trace when their code records the best run or leave that direction behind **Reveal a clue**. If the user then proposes `[1,1]` with an expected result of `2`, credit their discovery even if the stored counterexample was `[0,1,1]`. If they only revealed the input, credit them for deriving the expected output and trace when they do so. Every specific nudge, including one given verbally about where the failure occurs, counts as assistance.

## App integration and evidence

- **One source of truth.** Extend the existing DSA problem, practice thread, workbench, and review job. Treat a coding prompt from an assistant as a proposal. A user confirms the statement, especially constraints that the assistant inferred. Use the existing DSA workspace entry point as a second way into the same workflow. Keep one authoritative reviewed code snapshot and one active review per practice thread, with older versions in history.
- **Server-held reveal content.** The current review returns its full report from the code-review API and stores a copy in practice-event data. Guided review needs a safe summary projection. Keep the case inputs, outputs, trace, issue location, and full prose from protected findings out of normal API responses, practice events, activity previews, and unrestricted chat prompts until their respective reveal actions commit. An HTML disclosure can display an already revealed item. Opening the editor, closing a panel, switching devices, or reloading only reads the current state.
- **Structured disclosure.** Store owner, workspace, practice ID, review/submission ID, finding fingerprint, reveal level, ordered guess and reveal events, and the level effective when each guess was submitted. The server uses authorization-scoped, idempotent reveal and guess writes. Stamp exposure before returning content and carry the recorded state into the next tutor turn. Reject stale reveal requests for a previous code review or show them explicitly in that review’s history. Commit order resolves simultaneous guesses and reveals across devices. Treat reports from the prior full-review flow as previously available when the app cannot establish exposure.
- **Private guess assessment.** Send the problem, submitted code and user-proposed case or reasoning to the existing grading tier in a bounded structured call. Let it judge the proposed case independently of the hidden example. Publish a typed result such as valid counterexample, appears to pass, invalid input, or uncertain, with information grounded in the user's guess. Keep the hidden counterexample and its outputs out of the normal tutor prompt. For unrevealed follow-ups, use safe response templates or a constrained result restricted to the user's evidence and exposed hints. Failure or budget refusal preserves the submitted guess and labels it unassessed. Already prepared reveal content can be read without another model call.
- **Learning credit.** Track finding the input, predicting expected behavior, tracing current code, and making a fix separately. Mark each with the assistance available when the user first demonstrated it. A neutral request to think leaves the specific case undisclosed. Prior clues or reveals remain visible in the recap. No recorded reveal means the answer was supplied before app-provided help for that detail. It cannot establish whether the user consulted anything outside the app.

## Build order and acceptance

1. Add guided review at the existing editor entry point. Implement server-side filtering, incremental reveal actions, and a small editor card. Verify that the unrevealed payloads also stay clean during polling, refresh, transcript resume and full review generation.
2. Bind the card to the existing chat-to-practice actions and add pasted statements and assistant-proposed problem handoff. Route user guesses entered in either surface to the same review and evidence sequence. Keep the text draft and user-proposed problem recoverable on a failed import or slow review.
3. Add concise debrief/history labels and build the Mac app after exercising the complete journey. Test a real session with the owner to check the tutor's phrasing and pacing once the mechanics pass.

- Start one session from a pasted problem in chat and another from an assistant proposal. Confirm pressing **Open editor** opens the correct problem and that a LeetCode URL follows existing import and fallback behavior.
- With a predicted failing case, inspect normal responses and history for hidden input, output, trace and revealing prose. Replay one reveal twice and reopen from another device. Verify each layer appears independently and the next chat turn knows what was seen.
- Submit an alternate correct counterexample before any reveal and a plausible but passing case after a clue. Confirm the alternate is accepted, the passing guess gets feedback on its own input, and the hidden case remains undisclosed. Also check invalid input, incorrect expected output, multiple valid outputs, and uncertain assessments.
- Change and resubmit the code while another device still has an older review open. The old reveal cannot update the new review. A rediscovered issue retains recorded exposure, and the new submission remains distinct from the old code snapshot.
- Verify one ready review and a no-model or budget-refused review. A refused guess remains editable and the tutor makes no correctness claim for it. Confirm existing interview behavior and access restrictions remain in effect.
