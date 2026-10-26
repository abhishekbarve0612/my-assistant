# Seven things that needed nothing from you — 26 October 2026

Built after live voice, from the scope review's list of work that needs no accounts or keys.
All of it runs in demo mode; nothing here calls a paid service unless a live model is set.

## Connection health (Settings > Connections > Connection health)

Every outside service in one list: chat model, background jobs, Ollama, voice, Calendar,
Gmail, Telegram, phone notifications, web search, editor link and the nightly backup. Each
says whether it works, when it last did, its last error, and how to fix it. Free checks have a
Test button (Ollama, speech server, Calendar, Gmail, Telegram, SearXNG); paid models and paid
search are judged by use, never called just to check. `GET /connections`,
`POST /connections/{key}/test`; migration 1120.

## Nightly backups (Settings > Data > Backups)

The worker backs up once a day after 3am (`ASSISTANT_BACKUP_HOUR`), keeps the newest 14
(`ASSISTANT_BACKUP_KEEP`), into `data/backups` or `ASSISTANT_BACKUP_DIR` (an iCloud Drive
folder keeps a copy off the Mac; `off` turns it off). "Back up now" makes one on the spot.
Connection health flags a failed backup or none for two days.

## Start with the Mac

`uv run python -m assistant autostart install` (add `--speech` for the mlx-audio server)
writes macOS launch agents that start the assistant at login and again ten seconds after a
crash. `autostart status | stop | start | remove`. Logs in `data/logs/`. A restore stops and
restarts it by itself. Setup step 1 has the details.

## Sunday week on Telegram

At the weekly check-in time (Sunday 19:00 by default) the linked chat gets the week: the
check-in's note (with a live model), days with practice, each kind counted (answers, recall,
mock interviews, DSA, labs, project tasks), last week's total beside it, finished and dropped
items per goal, and next week's focus. Personal goals are left out. Migration 1130.

## Recall questions from your own notes and sources

A "Recall questions" button on every note (yours and study guides) and every source queues
3-5 questions drawn from across it, waiting on Practice for your OK. Each version is asked
once. `POST /workspaces/{id}/recall-items/from`. Needs a live model to write the questions.

## How spoken interview answers sounded

Live voice now sends how long each turn was spoken for (migration 1140). The interview
feedback gets a "How it sounded" card: words a minute, filler words heard ("basically",
"you know", "like,"; Whisper drops many ums), stretches over three minutes without a break,
and, for HR and screening, story answers under 45 s or over 2.5 min. Counted, so it works in
demo mode. The scoring model is told the pace and filler rate too.

## Prep for a specific job (Interview > Job prep)

Paste a posting, pick 1-3 weeks. You get:
- the skills it asks for, required or nice to have (a fixed list of backend topics in demo
  mode; with a live model the `job_skills` policy reads the posting, quoting it for each);
- a gap map: what your notes, sources, practised answers, recall questions and scored
  interviews show for each, as "no evidence yet", "some" or "solid", with the counts;
- a week-by-week plan, required gaps first: learn and practise, DSA problems, and a mock
  interview to end each week (full length in the last). Solid skills are skipped.

"Add this plan to my goals" makes one goal and an action per step, due at the end of its
week. Nothing is added before that. Migration 1150.

## Checks

- Backend: 1011 tests pass (new: connections, nightly backup, autostart, Telegram week,
  recall from material, delivery notes, job prep). Ruff clean on changed files.
- Web: 602 tests pass, `tsc` clean, `vite build` ok.

## Needs you

- `autostart install` on the Mac (then `autostart status`).
- Pick a backup folder if you want copies off the Mac.
- A live model for recall questions from notes and for reading postings (the fixed list
  works without one).
- A real spoken interview to see if the pace and filler thresholds feel right.
