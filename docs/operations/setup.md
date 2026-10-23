# Setup

V1 runs on your Mac, bound to `127.0.0.1`. Nothing is reachable from other devices, and no
passphrase is needed while the app stays on loopback.

## First run

```sh
uv sync
uv run python -m assistant run      # API and worker on http://127.0.0.1:8000
npm --prefix web ci && npm --prefix web run build   # served at / once web/dist exists
```

Settings are environment variables prefixed with `ASSISTANT_`, or lines in a `.env` file in
the directory you start the app from.

| Setting | Default | What it does |
| --- | --- | --- |
| `ASSISTANT_DATA_DIR` | `data` | Database, blobs, exports and backups. Never put it inside a source folder. |
| `ASSISTANT_TIMEZONE` | `Asia/Kolkata` | Dates for daily plans, reminders and daily budgets. |
| `ASSISTANT_PROVIDER_MODE` | `demo` | `demo` makes no paid calls. `live` sends model work to Anthropic. |
| `ASSISTANT_CONVERSATION_MODEL` | unset | Tutoring, coaching, study guides and note reviews. |
| `ASSISTANT_BACKGROUND_MODEL` | unset | Preparation, exercises, question imports and other background jobs (a cheaper model). |
| `ASSISTANT_LIGHT_MODEL` | background model | Small structured jobs: bookmarks, recall questions, misconception checks. Use the cheapest model whose evals pass. |
| `ASSISTANT_BRAVE_API_KEY` | unset | Brave Search, for web research on models without their own search. Also set its price per 1,000 searches in Settings > Web research; without a price Brave stays off. |
| `ASSISTANT_ANTHROPIC_API_KEY` | unset | Also read from `ANTHROPIC_API_KEY`. |
| `ASSISTANT_GOOGLE_CLIENT_SECRETS_FILE` | unset | OAuth client file for Google Calendar and Gmail (below). |
| `ASSISTANT_GOOGLE_MAIL_REDIRECT_URI` | `http://127.0.0.1:8000/api/v1/mail/callback` | Where Google returns after the Gmail sign-in. |
| `ASSISTANT_PHONE_HOST` | unset | The Mac's Tailscale name for phone access. See [phone.md](phone.md). |
| `ASSISTANT_PUSH_CONTACT` | unset | Contact address push services see for this sender (`mailto:` or `https:`). Defaults to `https://` plus the phone host. |

## Going live: set a spending limit first

Live mode refuses paid work until a session limit and a daily limit are set. Set both in
Settings, or with `PATCH /api/v1/budgets`
(`{"session_limit_usd": "0.50", "day_limit_usd": "2.00", "request_id": "..."}`).
`GET /api/v1/usage` shows today's spending against the daily limit.

## Source folders

Add a folder of notes in Settings, or with `POST /api/v1/source-folders`
(`path`, `kind` = `web_notes` or `plain`, optional `scan_interval_s` and `workspace_ids`).
The first scan starts at once and later scans run on the interval. If a folder is moved or
unmounted, the startup check logs a warning and the folder's sources stay as they were.

## Google Calendar (reminders on your phone)

Reminders are written as events in a calendar the app creates in your Google account. The app
only asks for the `calendar.app.created` scope, so it can see and change only that calendar.

1. In Google Cloud Console, create a project, enable the Google Calendar API, and create an
   OAuth client ("Web application"). Add the redirect URI
   `http://127.0.0.1:8000/api/v1/calendar/callback`. While the consent screen is in testing,
   add your Google account as a test user.
2. Download the client JSON somewhere outside the data directory and set
   `ASSISTANT_GOOGLE_CLIENT_SECRETS_FILE=/path/to/client_secret.json`. If you run on another
   port, also set `ASSISTANT_GOOGLE_REDIRECT_URI` to match the registered URI.
3. Restart the app and choose Connect calendar in Settings. Your phone shows the events once
   the calendar is visible in the Google Calendar app.

To revoke access, choose Disconnect in Settings (this removes the stored token), and remove
the app under "Third-party access" in your Google account if you want Google to forget the
grant too. The events already written stay in the app's calendar until you delete it.

## Gmail (one label, read-only)

The assistant can turn bills, renewals, interviews and deadlines from your mail into
suggested to-dos. It reads only messages that carry one label you choose (default
`Assistant`; a Gmail filter can add it for you).

1. Use the same OAuth client as the calendar. Enable the Gmail API in the same Google Cloud
   project, add the scope `gmail.readonly` to the consent screen, and register
   `http://127.0.0.1:8000/api/v1/mail/callback` as a second redirect URI.
2. In Settings > Gmail, name the label and choose Connect Gmail. Google shows its own consent
   screen; the sign-in token is kept in `secrets/google-gmail-token.json`, separate from the
   calendar's.
3. The app checks the label every hour (or when you choose Check now). Each new message is
   read once; only what was found is kept (kind, title, date, amount, the line it came from,
   and a link back to Gmail). The body is never stored.

Google cannot narrow `gmail.readonly` to one label, so the app does: it lists only that label
and drops any message without it unread. Suggestions are personal: the mentor sees pending
ones, the tutor and coach never do. While the consent screen is in testing mode, Google ends
the sign-in after 7 days; Settings then asks you to connect again.

Disconnect in Settings revokes the token and deletes everything extracted. To-dos you already
added stay unless you untick "Keep to-dos I added from mail".

## Capture from the browser (bookmarklet)

In Settings > Capture from the browser, choose Set up this device. That browser gets its own
capture key (kept in the app's local storage, never in the bookmarklet), and the section shows
a "Save to assistant" link: drag it to the bookmarks bar. On a phone, copy it and paste it as a
bookmark's address; open the app over Tailscale first, so the bookmarklet points there.

On any page, click the bookmark. It opens the app's capture page and hands it the page's
address, title and text (or only what you selected). The capture page shows exactly what will
be saved; choose the workspace and Save. The source keeps the page address as its origin.

- The bookmarklet reads nothing but the address, title and text. The capture page sends the
  key as a bearer header and never sends cookies; a session cookie alone cannot capture.
- Pages that block pop-ups need pop-ups allowed once. Video players, embedded frames and
  protected readers are not captured.
- Revoke a device in the same section; its capture page then says capture was turned off.

## Checks

`GET /api/v1/maintenance/health` repeats the startup checks: database integrity, SQLite FTS5
support, files the database references but cannot find, missing source folders, and a
missing Google client file. The checks only report; they never repair or reset anything.
