# V4 release evidence

Recorded 23 October 2026, on commit `5ecd493` and the commit that adds this file. The
environment was Linux 6.18 (a cloud build container), Python 3.13, Node 22 and headless
Chromium. Everything ran in **demo mode**: no live model, Brave or Google account has been
called, and nothing has been deployed or pushed anywhere.

V4 follows the approved plan (Claude Doc "Assistant V4 plan", accepted 23 October with all ten
recommendations): agent tuning first (Phase H), then Brave search and the app's own page
reader (I), read-only Gmail for one label (J), and capture from the browser (K). Web Notes
publishing (L) is deferred past V4.

## Automated checks

| Command | Result |
| --- | --- |
| `uv run pytest -q` | 681 passed (about 103 s) |
| `uv run ruff check .` and `ruff format --check .` | clean |
| `uv run python -m evals.v1.run --demo` | 65/65 cases passed |
| `uv run python -m evals.v4.replay` | see the replay table below |
| `npm --prefix web run typecheck` | no errors |
| `npm --prefix web test -- --run` | 124 tests in 27 files passed |
| `npm --prefix web run build` | built; JS 391 kB (109 kB gzip) |

## Phase H: what the agent sends, before and after

`evals/v4/replay.py` measures, without calling a model, the requests the app builds: the first
request of every eval case, and a 60-turn tutor thread. Each step was re-measured with the
same script on its own commit; the JSON for each is in `docs/release/v4/`. Tokens are
estimates at about four bytes a token.

| Step | 60-turn thread: prefix reused | Turns that missed the history cache | Last request | Interviewer turn | Thinking partner turn |
| --- | --- | --- | --- | --- | --- |
| Baseline (`7b7d2b7`) | 67% | 40 of 59 | ~2,990 tokens | ~2,180 | ~1,870 |
| H2 history in blocks of 10 | 92% | 8 | ~2,990 | ~2,180 | ~1,870 |
| H3 tools per role | 92% | 8 | ~2,990 | ~1,090 | ~1,050 |
| H7 long-thread summary | 91% | 8 | ~3,590 | ~1,090 | ~1,050 |
| Final (`5ecd493`) | 91% | 8 | ~3,590 | ~1,090 | ~1,050 |

- **H2** is the big win: the history window now moves once every ten messages, so a long
  thread reads its whole history from the cache on 51 of 59 turns instead of 19.
- **H3** halves the interviewer's and thinking partner's requests (1 and 3 tools instead of
  12). Tutor, coach and mentor keep the full set.
- **H7** costs about 600 tokens on the last request of a 60-turn thread: the slow layer now
  carries "Earlier in this thread" (a background summary with a live model, the owner's own
  dropped lines in demo mode). A test proves a fact from message 5 is still in view at
  message 61. The slow layer changes only when the window moves, so the cache still holds.
- **H4** adds a light tier (`ASSISTANT_LIGHT_MODEL`, falling back to the background model)
  for recall, bookmark, misconception and mail-extract jobs, and medium effort for reviews
  and grading. **H5** sends "no rush" background calls through Message Batches; a test shows
  a two-call job deferred, polled and charged once at half price. **H6** runs read-only tool
  calls of one round together, caps results at 16,000 characters with a note, and skips
  retrieval prefetch for mentor and interviewer turns.
- Every model call is now traced (`model_calls`), and Settings > Usage shows cost per turn,
  cache share and a row per role or job.

Cost per turn on a real model is not measured yet: that needs a live run.

## Phases I, J, K

- **I, Brave and the page reader.** A research setting (automatic, model's own search, Brave,
  off) and a Brave price per 1,000 searches. Brave stays off until it has a key and a price.
  Tests cover search and cite on a model without server tools, the per-turn limits, an
  unpriced setup offering no research, and a redirect to a local address being refused.
- **J, Gmail for one label.** Tested against a fake Gmail: mail without the label is never
  fetched, a message that loses the label between list and read is dropped unread, every
  suggestion quotes its source line (a model's quote must appear in the message), no body is
  stored anywhere in the database, accepting makes a dated to-do, only the mentor sees pending
  items, an expired sign-in asks for a reconnect, and disconnecting revokes the token and
  deletes the extracted data (and the to-dos, if asked).
- **K, capture from the browser.** Backend tests: a capture lands as a source with its URL and
  title, the stored text is the previewed text, a retry does not save twice, a revoked key is
  refused, and a real session cookie alone cannot capture. Web tests run the bookmarklet code
  itself and check it hands the page only to the app's origin and carries no secret.

## Browser acceptance (demo mode)

The app was started with `python -m assistant run` against an empty data folder, with one
workspace. A second local server stood in for a signed-in site, with its own session cookie,
and the browser also held a cookie for the app's host. At 390 and 1440 pixels wide, headless
Chromium:

- opened Settings, set up capture for that browser, and read the bookmarklet link (it holds
  the app's address and no key);
- opened the stand-in site, ran the bookmarklet, and got the capture page as a pop-up. The
  preview showed the article's title, address and text (the site's menu, outside the article,
  was left out);
- saved it. The source appeared in the workspace with origin `capture` and the page address.
  Both capture requests carried the bearer key and **no cookie** at all;
- found no horizontal scrolling and no script errors.

Screens: [Settings at 390](screens/v4_settings_390.png),
[Settings at 1440](screens/v4_settings_1440.png),
[capture preview at 390](screens/v4_capture_preview_390.png),
[capture preview at 1440](screens/v4_capture_preview_1440.png).

## Known limits

- **Cancelled batch jobs.** Cancelling a job while it waits on a batch leaves that call's
  budget hold in place until it is reconciled by hand.
- **"No rush" study guides** are an API flag only; the web app has no switch for it yet.
  Preparation exercises use batches automatically.
- **Bookmarks** are not linked to the long-thread summary, because bookmarks belong to study
  sessions, not threads.
- **Gmail** uses its own consent and token file (same OAuth client as the calendar), so it
  needs the second redirect URI registered. The evening summary does not list mail
  suggestions yet; the mentor does.
- **Capture** depends on pop-ups being allowed, and on iPhone Safari keeping the link between
  the page and the pop-up. It is not tested on real sites yet: that needs the 3 to 5 sites
  he uses.

## What still needs Abhishek

- An Anthropic API key and a small budget, for a live eval run and real cost-per-turn numbers.
- A Brave Search API key and its price per 1,000 searches.
- The Google OAuth client with Calendar and read-only Gmail, his account as a test user, and
  both redirect URIs; then the Gmail label to read.
- 3 to 5 sites to try the bookmarklet on, on the Mac and the phone.
- Where the repository should live. Nothing has been pushed.
