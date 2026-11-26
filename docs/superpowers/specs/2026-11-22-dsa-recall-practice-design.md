# DSA recall practice

22 November 2026 · Proposed design for My Assistant

## Goal

Build a repeatable way to start an unfamiliar problem, recover when a line of attack stalls, and derive, implement and explain a Java solution under interview conditions. The starting point is roughly 400 prior LeetCode solves, including repeated solves. The user reports that similar practice can take two minutes, half an hour, or end without a solution. The survey pointed to searching for a pattern early. The live example below identified a more specific block to train first: determining which part of the input or result each requirement applies to. Reassess the diagnosis across more attempts. Use concept review when a specific gap shows up in an attempt.

The module is a dedicated **DSA practice** destination within My Assistant. Extend the existing `/dsa` page and practice thread. Keep problem entry, guided Tutor, timed Interview, pen-and-paper rounds, recaps and history available. Add a short Recall round and a Java reference with drills. The existing Today re-solve card should become one entry point into Recall.

The [guided debugging design](2026-11-22-dsa-guided-debugging-design.md) covers the chat-to-editor journey and how a graded submission supports reasoning before the user reveals a counterexample.

### Evidence from the two-round diagnostic

- **Trapping Rain Water, familiar.** The user immediately recalled the two boundary maxima and correctly traced the total of `7`. The attempt established the water calculation. Pointer movement and implementation were outside this short check.
- **Minimum contiguous deletion for distinct remaining values, prior exposure unconfirmed.** The user proposed a window that could contain one duplicate. Even after trying a deletion by hand, they treated uniqueness as a local adjacency rule. Once the tutor clarified that contiguity governs the deleted block and uniqueness governs the whole remainder, then supplied a two-element lower bound, the user found a valid minimum-length deletion. Record this as a corrected interpretation and a successful worked example with reasoning help. A general algorithm was outside this short check.

## Opening the module

| Control | What happens |
| --- | --- |
| **Start practice** | Opens the next bite-sized Recall activity. Initially prioritize a short round that ends at a workable approach. Offer full solves as well. Show the estimated time and a neutral label before launch. Resume an unfinished round first. |
| **Open a problem** | Continue to accept a saved problem, LeetCode number/name/link or pasted statement. Choose Recall, Tutor or Interview for that problem. |
| **Java drills** | Answer short prompts about a single operation. Open the searchable Java reference on demand. |
| **History** | See the last submitted attempt, first sticking point, help used, assessment basis and next review date. Show previous answers only outside active Recall or Interview. |

## A Recall round

1. **Start with the statement and a blank draft.** Give the user one prompt, such as “What would you try first?” Show the constraints and sample inputs. Hide pattern tags, suggested complexity, templates, earlier code and notes, and any previous verdict. Use a neutral title for queue-selected rounds when the original title names the approach. Standard editor syntax highlighting can stay available. Hide related chat history and suppress solution-bearing previews across active-round views.
2. **Save the first meaningful attempt.** A few lines of reasoning, pseudocode, Java or “I’m stuck” are valid submissions. An optional default timebox of about 12 minutes helps pace a full round. Expiry offers Submit or Continue and keeps the draft. A short round can take 3–5 minutes and end at a workable plan, with a separate option to continue into code. Targeted follow-ups can ask for one recurrence, invariant or boundary decision.
3. **Help at the point of failure.** Before providing help, save the initial reasoning if any and ask what is blocking progress when the answer is ambiguous. Give one intervention at a time: a neutral clarification, then a targeted nudge, then a worked step when asked. Clarifications about the statement are free of technique cues. A Java lookup is available during Recall and should answer only the selected operation. For example, show how `substring` handles its bounds without hinting where it belongs in this problem. Interview continues to use the existing timed, end-feedback mode with the reference unavailable inside the interview.
4. **Finish with a trace and a short explanation.** In a short round, check that the plan would produce a valid answer and account for all required candidates or cases. In a full round, ask the user to trace one example, explain why the key step is valid, and state time and space complexity. Assess these separately from code correctness. Return one concrete sticking point, the evidence behind it, and the next activity. Offer a worked solution after the round ends or on an explicit reveal action, and record what was shown. Finishing a short round also offers the option to keep solving with the answer hidden.

Example of useful feedback: “Your state was correct: `dp[i][j]` compares the two prefixes. The first missing step was the mismatch case. Next time you’ll derive that recurrence from a blank slate.” Feedback on code alone should leave unobserved reasoning unassessed. A reported LeetCode acceptance, a tutor assessment, and a manually traced example have different evidence and should be labeled as such.

### Recovering when the approach stalls

Give the user room to take a first shot. When they ask for help, use their draft to select one question at a time from this progression:

1. **Check a tiny example by hand.** Ask what answer they would return and what makes it valid. If their trace applies a requirement to the wrong part of the problem, ask one targeted question about that scope. For the deletion exercise, ask “If two equal values are far apart after the deletion, is the result valid?” If needed, clarify the rule directly, then let the user retry the example. Keep candidate selection, an optimality argument, and algorithm choice for later prompts.
2. **Turn the manual steps into a repeatable procedure.** Ask what candidates they considered, how they checked each one, and what guarantees the procedure covers the required cases. A direct construction can also be a valid first approach. Accept an efficient approach right away if they can explain and trace it. Brute force is a recovery option when a working approach is missing.
3. **Find something specific to improve.** Once a correct baseline is on the page, ask what work it repeats or what the input guarantees would let them skip. Use the constraints to decide whether optimization is required. A pattern name is useful when it explains how to reduce that work or exploit that guarantee.

For example, when asked to count contiguous subarrays that sum to `3` in `[2, -1, 2]`, the assistant can first ask how the user would find the answer by hand. A usable baseline is to choose each start index, extend one end index at a time, maintain a running sum, and count each match. This works with negative values and gives an `O(n²)` starting point for a later optimization. The active prompt leaves the baseline and any faster method for the user to derive.

Record the first blocked stage and whether the user reached a correct approach unaided, after a general process prompt, or after a technique-specific hint. Save the first candidate plan and any draft revision separately from the final code. In a short round, a correct baseline counts as a successful start. Full solve and interview evidence still checks correctness and the required complexity. If the user repeatedly struggles to complete a baseline after the general prompts, use the captured attempt to distinguish incomplete candidate coverage, a mistaken validity check, and a specific prerequisite gap before choosing the next exercise.

## What the module practises next

| First sticking point | Next activity | Evidence to capture |
| --- | --- | --- |
| Applying a requirement to the wrong part of the input or result | Ask the user to judge one concrete candidate that distinguishes the two readings, then retry the original example. | Their initial interpretation, the clarification supplied, and their revised validity check. |
| Starting or choosing an approach | Use a short round on an untagged statement. Work a small example by hand, then turn the steps into a correct baseline. | User's first action, candidate plan, and any process or technique prompt. |
| Improving a correct baseline | Find repeated work or an input guarantee that lets the user eliminate work. | Baseline, its cost, and reasoning for the proposed improvement. |
| Explaining why the approach works | State the DP subproblem or binary-search invariant, then explain one update on a tiny input. | The rule in the user's words and a trace. |
| Turning the approach into code | Write the loop or recurrence from scratch and check a boundary case. | Draft before help, final code and the boundary explanation. |
| Remembering a Java operation | One short operation drill, followed by using it in ordinary problem practice. | Operation selection and semantics, including relevant bounds or preconditions. |
| Missing a test case or complexity argument | Produce a counterexample or count the work explicitly. | Actual test or cost argument. |

If several issues are observed, choose the earliest one that prevented progress. The user can correct the diagnosis and choose a different follow-up. Keep these signals distinct:

- **Method:** no recorded approach help, general process prompt, method-specific reasoning help, or unassessed. Store statement clarifications as their own events. If the tutor supplies a property needed to prove the answer, such as a lower bound, record it as reasoning help even when no algorithm is named. Record worked-solution exposure separately. A method reached before a syntax lookup can still count as recalled.
- **Java:** without lookup, used a reference, or unassessed. A working implementation after a lookup remains useful practice with that lookup recorded.
- **Task relationship:** repeat of a known problem or a different reviewed problem requiring the same underlying reasoning. Record known prior exposure when the user reports it or when the app has a matching history. A later unaided repeat shows delayed recall. A reviewed alternative with unknown prior exposure is labeled accordingly. A numeric edit alone is insufficient as a transfer check.

### The first two rounds

| Problem | Cold prompt | Check before marking reasoning sound | Follow-up |
| --- | --- | --- | --- |
| Longest Common Subsequence | “Given two strings, return the length of their longest shared subsequence. Describe your first workable approach.” | For the standard DP solution, define the state in terms of prefixes. Derive the match and mismatch cases and the empty-prefix base case. Trace `"ab"` and `"ba"`. Accept other correct approaches with a sound explanation. | Rebuild the chosen weak step after a delay. Then try a reviewed problem such as Uncrossed Lines as a different formulation of order-preserving matching. Hide its relationship to LCS until the debrief. |
| Find Peak Element | “Given an array with unequal adjacent values, return the index of any peak. The outside neighbors are treated as negative infinity. Aim for logarithmic time.” | Explain why comparing `nums[mid]` with `nums[mid + 1]` leaves at least one peak on the retained side. Write the updates and trace a singleton, a rising array and a falling array. | First re-create both boundary updates. Then use a reviewed alternative such as a mountain-array peak, whose stronger input guarantee should be stated and whose reasoning should be assessed separately. |

Seed the first practice list with these two and four to six other previously attempted problems from the user's current history or a manually entered list. Mix familiar areas such as arrays, hashing, sliding window, trees and linked lists. Interleave one untitled prompt the user confirms they have never seen when available, so that early evidence includes starting from an unfamiliar statement. Do not require a LeetCode account import to start. If the app has no history beyond the two examples, start with those two.

## Java drills and reference

Organize by intent so a user can search “find an element” or “slice a string” without already knowing a method name. Each short drill asks for the operation and one relevant trap. Keep examples independent of the active problem. Start with arrays, strings, maps, sets and `ArrayDeque` operations that recur in interviews. Use the existing recall system for drill review. Give each exercise a stable ID so missing the same operation twice strengthens one review item.

| Intent | Reference entry | Sample drill |
| --- | --- | --- |
| Extract characters from a string | `s.substring(start, end)` includes `start` and excludes `end`. `s.charAt(i)` returns the `char` at index `i`. | Extract `"ell"` from `"hello"` and name both indices. |
| Find text in a string | `s.indexOf(target)` returns the first match index or `-1`. `s.contains(target)` returns a boolean. | Find the position of `"lo"` in `"hello"`. Then test only whether it appears. |
| Find a value in an `int[]` | Scan an unsorted array. For an array sorted in ascending order, `Arrays.binarySearch(a, target)` returns a match index or a negative value encoding the insertion point. | Find whether `7` occurs in an unsorted `int[]`. Then say what changes when the input is sorted. |
| Sort or take a slice of an array | `Arrays.sort(a)` sorts in place. `Arrays.copyOfRange(a, from, to)` copies with an exclusive upper bound and can pad beyond the original end. | Copy indices 1 and 2 into a new array, then sort the copy. |
| Count occurrences or track seen values | `map.getOrDefault(x, 0)` reads a default and `map.merge(x, 1, Integer::sum)` increments a count. `seen.add(x)` reports whether the value was newly added. | Count an integer, then use a set to detect a repeat. |
| Maintain a queue or stack | Use `offerLast` and `pollFirst` for a queue. Use `push` and `pop` for a stack. Use `peek` when you need to inspect the top without removal. | Pick the operations for BFS and name the order in which elements leave. |

## Scheduling and interview readiness

- **One main round at a time.** Prioritize resumed work, then a due recall item for an observed block. Prefer a reviewed alternative after a sound delayed repeat. When there is no reviewed alternative, show a familiar repeat or offer a new problem as practice. Expose the selection reason after the attempt if it would reveal the technique beforehand. Let the user skip without recording a failure, or choose another problem.
- **Use the existing schedules.** Full same-problem re-solves belong to the DSA revisit scheduler. Java and targeted reasoning mini-drills belong to Learning recall. Reuse the existing first re-solve gap of three local days for help-heavy attempts. Apply the existing adaptive intervals to qualified re-solves. An explicitly selected old problem can be added to the revisit queue even if the first new attempt goes well. Only a substantive full attempt with an assessment of the solution can advance or reset the full re-solve grade. A short round may update its own reasoning item, and an incomplete, skipped or unassessed round leaves the full due item in place. Keep the Today card and `/dsa` backed by the same due item. When a mini-drill and a full re-solve target the same reasoning, avoid showing the mini-drill immediately before the re-solve. Leave Java-only review independent from algorithm review.
- **Budget for workdays.** Start with one or two 3–5 minute rounds and a brief debrief. Offer a full Recall round on days with roughly 15–20 minutes. Fit a short Java drill in when relevant or requested. Full interview simulations have a separate timed slot. These are adjustable starting points.
- **Show trends people can act on.** Start with how often the user reaches a workable plan and what help they need. Report familiar and unfamiliar attempts separately and show the denominator. Also show delayed re-solves by help used, different reviewed problems completed with sound reasoning, Java lookups by operation, and timed rounds with a solution, trace and explanation. Treat elapsed time as context for comparable attempts. Use the evidence to suggest an interview round without a readiness score.

## Implementation sequence

1. **Recall round and evidence.** Add short and full Recall activities using the current problem and thread lifecycle. Build the general recovery prompts and the assessment of a first workable plan. Record the first and final drafts, changes in assistance, the first sticking point and the assessment source as DSA attempt evidence. Use the evidence and provenance conventions from the learning companion. Add the Today entry and have both entry points resolve to the same re-solve. Old sessions remain available as history with unknown evidence where the app cannot reconstruct it.
2. **Java reference and targeted follow-ups.** Add the authored, versioned Java reference and prompts. Reuse Learning recall for due dates and grade these short drills against the specific operation, its behavior and any required precondition. Any open-reference action during Recall should be recorded before the relevant content is returned. Seed diagnostics and grading cases for LCS and Find Peak Element.
3. **Reviewed alternatives and interview progression.** Map a small set of reviewed problem pairs, check known exposure, and link them to the same skills with explicit lineage. Surface the results in history and offer the existing interview simulator as the next step. Review the default workload after the first set of real sessions.

Keep due-item selection and assistance recording deterministic. A live tutoring model can evaluate submitted reasoning under existing limits. During the blank-slate phase keep the worked answer, solved code and earlier tutor context out of the active UI and model prompt. Provide the grader with them only in a private assessment step or after a recorded reveal. Saved problems, vetted drill cards, drafts and due items should be usable when LeetCode or a model is unavailable. Without a grader, support user-labeled self-review and clearly mark reasoning as unassessed. Use request receipts for submit and reveal actions so retries and two-device use preserve one attempt and one schedule change. Persist evidence before queuing a recap, with owner and workspace scope and the existing deletion/export policies.

## Release checks

- Start an LCS re-solve from Today and `/dsa`. Confirm both resolve to the same item. Before the first submission, response payloads visible to the client contain no saved solution, technique tag, or previous recap. Resuming on a second device preserves the same draft and reveal history.
- In a short round, submit “I’m trying to figure out if this is sliding window.” Offer one process question about manually solving a sample and keep the technique hidden. A correct baseline submitted after that question counts as a prompted start. It cannot be counted as a full solve or as an unaided start. An immediate correct optimized plan can pass the short round directly. Continuing to a full solve keeps the first plan and help history and starts with the solution hidden.
- In the contiguous-deletion exercise with `[4, 1, 2, 1, 3, 2]`, propose deleting only the first `1` because the remaining `2`s are separated. Detect the misread requirement and clarify that uniqueness applies across the entire remainder. Accept deleting indices `1` and `2` as a valid worked example. If the assistant supplied the lower bound, the recap credits the user for finding a valid deletion and attributes the minimum-length argument to the assistant.
- Submit a correct peak-search idea, then look up a Java operation and finish the implementation. The recap credits the method with no recorded approach help and records the Java lookup. A code-only answer leaves the explanation unassessed. A method hint before submission changes the method evidence.
- End an empty round, skip a due item, and replay a submit or reveal after a timeout. No unsupported solve grade, duplicate attempt, duplicate reveal or duplicate due item is created.
- Repeat LCS after the due date and submit a reviewed alternative separately. Report the first as delayed recall. Report the second with its task relationship and known-exposure status. A reworded duplicate cannot count as a different problem.
- Confirm that Java-only review, a full re-solve and a targeted reasoning drill have one canonical schedule each, and that a scheduled prompt does not reveal the approach to a full round that is about to start. In an existing real-style interview, check that results first appear after the round ends.
- Review the first attempts from at least one familiar and one confirmed unfamiliar problem with the owner. Compare the point where progress first stopped against the survey diagnosis, and check whether the general process prompt helped them produce a valid candidate plan. Revise the diagnosis and the recommended activity if the evidence points elsewhere.

## Choices for review

Java is the proposed default. Short Recall rounds are the starting priority given the diagnostic answers. The first batch uses selected old problems, an unfamiliar prompt where available, and two reviewed alternatives. The independent build review should check answer leakage, scheduling, and the grading difference between a successful start and a full solve before implementation.
