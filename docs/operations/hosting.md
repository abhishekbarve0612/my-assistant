# Where the app runs

V1 runs only on your Mac. The API and the background worker start together with
`python -m assistant run`, bound to `127.0.0.1`.

To use this same app from another Mac or phone, keep it on this host and open its private
HTTPS address through Tailscale. Speech, Ollama, Docker search and source folders stay on
the host; the other device needs only Tailscale and a browser. See
[access from another Mac or phone](phone.md) for setup and availability requirements.

## When the Mac sleeps

Nothing runs while the Mac is asleep or the app is stopped: no folder scans, no study guide or
recall jobs, no new reminders. Work that was queued resumes when the app runs again, and
reminders that were missed by more than ten minutes are gathered into one catch-up card
instead of firing late one by one.

Reminders already written to Google Calendar are different: Google delivers them to your
phone whether or not the Mac is awake. Each day's plan and the reminders it needs are written
ahead when the app runs, so keeping the app open for a while each morning is enough for the
day's reminders to reach the phone.

## Other addresses

Binding to anything other than loopback (`ASSISTANT_BIND_HOST`) turns on passphrase sign-in;
set the passphrase first with `uv run python -m assistant init`, and list the host names you
use in `ASSISTANT_ALLOWED_HOSTS`. V1 is not meant to be exposed beyond your own network.

## Data directory

Everything the app keeps is under `ASSISTANT_DATA_DIR`: the SQLite database, stored files
(`blobs/`), exports and backups. Time Machine covers it if it is in your home folder, but a
Time Machine copy taken while the app runs can catch the database mid-write; prefer
`python -m assistant backup` for a copy you intend to restore.

## Render

The web version can also run on Render, with API models instead of local ones. See
[Running the web version on Render](render.md).
