# V2 implementation plan: phone companion, then interview practice

Approved by Abhishek on 22 October 2026. The reasoning, risks and his answers are in the review
doc "Assistant V2 plan: interview practice and phone companion"
(https://claude.ai/artifact/BxwZR3VjurUTDHQpRAfwdZ). This file holds the build order, the
interfaces and what counts as done. V1's rules still apply: tests first, a migration range per
area (500s for companion, 600s for interview), owner scoping, request IDs on mutations, and a
commit per task.

## Decisions

- The phone reaches the Mac through Tailscale. `tailscale serve` provides HTTPS on the Mac's
  tailnet name and forwards to the app on `127.0.0.1:8000`. The app never binds to another
  address for this.
- There is one installable web app (PWA) for both phones. Android, installed through Chrome, is
  the main notification phone; the iPhone uses the same app from its home screen. There is no
  App Store and no native app. Wrapping the PWA as an Android APK is optional later.
- Notifications use Web Push signed with VAPID keys kept in the data folder. Google Calendar
  stays the backup for when the Mac sleeps. Telegram is a fallback channel and is not built
  unless web push fails on his phones.
- Interview kinds: technical first (DSA, Java and Spring Boot, LLD with OOP modelling, HLD), at
  a basic level. HR and screening rounds come after the technical ones.
- Questions come from his own files, imported as sources (uploads or a watched folder). An
  import job extracts questions, skips duplicates and adds new ones for bulk approval.
  Re-running the job adds only what is new. Single questions can be added by hand.
- No code execution in V2.
- The evening summary time is a setting: default 18:00, earliest 17:00.

## Phase A: phone companion

### A1. Reach the Mac from the phone

Settings gain `phone_host` (`ASSISTANT_PHONE_HOST`, for example `my-mac.tail1234.ts.net`).
Setting it adds the host to `allowed_hosts`, and the app refuses to start until a passphrase
exists (`python -m assistant init`).

A request is local only when no proxy forwarded it (no `X-Forwarded-For` or `Forwarded` header)
and its Host is not `phone_host`. Every other request needs a signed-in session, even though
the app listens on loopback, and its session cookie is `Secure`. Local requests on a loopback
bind keep V1's passphrase-free access. `GET /auth/session` reports `login` mode for remote
requests, so the web app shows its sign-in screen. `docs/operations/phone.md` covers
installing Tailscale on the Mac and the phones, `tailscale serve`, the setting, and a check.

Done when: a phone-host request and a forwarded request get 401 until sign-in; a local request
still needs nothing; the cookie is Secure on the phone host; startup fails without a
passphrase when `phone_host` is set; and a mutation whose Origin is the phone host is
accepted.

### A2. Installable phone shell

`web/public/manifest.webmanifest`, icons (192, 512, maskable), and `web/public/sw.js`. The
service worker caches only the built app shell (HTML, JS, CSS, fonts and icons) and never
caches `/api/` responses. Offline it shows "You're offline". The phone layout covers widths of
360 to 430 px. The backend serves the manifest and the service worker from `web/dist` with the
right content types, and serves `sw.js` with `Cache-Control: no-cache`.

Done when: a test confirms the service worker skips `/api/`, the manifest validates, and the
app installs on Android Chrome and iPhone Safari (checked in A6).

### A3. Phone Today

The V1 Today view already shows commissions, to-dos and the catch-up card, with done, snooze,
shrink and skip, and it fits at 360 to 430 px. So the phone uses that same view instead of a
second one, plus two changes for an app that sits in the background:

- Today reloads when the app returns to the foreground after 30 seconds or more, so a change
  made on the laptop shows up without a manual refresh.
- When the Mac can't be reached (asleep, the app stopped, or Tailscale off), the phone says
  that in plain words. It retries when the app is reopened or the network comes back.

Because API responses are never cached, there is no stale data to warn about. A combined
`/companion/today` endpoint is deferred until real use shows the per-workspace requests are
slow.

### A4. Phone notifications

Migration 500 adds `push_subscriptions` (owner, endpoint, keys, created, last success, failure
count). VAPID keys are generated once into `data/push/vapid.json`, which backups exclude.
`POST/DELETE /api/v1/companion/push-subscriptions` manage subscriptions. `PushChannel` joins
the reminder port with V1's quiet hours and daily cap. The lock-screen text for personal (Me)
reminders is generic. Gone subscriptions (404 or 410) are removed, and signing out removes
that device's subscription. Tests run against a recorded push service.

### A5. Evening summary

The `evening_summary_time` setting defaults to "18:00" and allows 17:00 to 23:59. Once a day
after that time, the worker writes a summary for each workspace with activity: done, moved,
and tomorrow's first step, with no streaks and no debt. It is written without a model, so demo
mode has it, and it is delivered in the app and by push. If nothing happened that day, nothing
is sent.

### A6. Phone acceptance (needs Abhishek)

Run on the Android phone first, then the iPhone: install, sign in, act on Today, receive a
reminder, read the summary, and check the lock-screen text.

## Phase B: interview practice

| Task | What | Done when |
| --- | --- | --- |
| B7 | Question bank (migration 600), plus an import job over sources with duplicate detection and bulk approval, and adding a question by hand | Re-importing adds nothing, a grown file adds only new questions, a reworded question becomes a new version, and unapproved questions stay out of sessions |
| B8 | Session lifecycle: kind, topic, level, timebox, hint policy, mode, and states | The timebox ends a session gracefully, a reconnect resumes it, and switching to tutoring is recorded |
| B9 | Interviewer policy, with its evals written first | Demo evals pass for each kind, the solution is withheld, hints come only on request, and care works |
| B10 | `interview_feedback` rubric, stored as rubric-reviewed attempts | Unquoted points are rejected, calibration answers come out in order, and disputes and recall work |
| B11 | Readiness and targeted commissions | Thin evidence is labelled, no outcome is predicted, and suggestions stay suggestions |
| B12 | Interview UI on the laptop, plus a readiness card on the phone | Works at 768 to 1440 px with the keyboard |
| B13 | Calibration set and release evidence | Demo checks are recorded, and a live run happens only with an approved `--budget-usd` |

Phase B gets a detailed breakdown like Phase A's before B7 starts.
