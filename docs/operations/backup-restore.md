# Backups, restore, export and deletion

## Backups (operator copies)

```sh
uv run python -m assistant backup        # prints data/backups/backup-<time>.zip
```

A backup holds a consistent copy of the database (taken with SQLite's backup API, so it is
safe while the app runs), every stored file the database references, and a manifest with a
SHA-256 hash for each entry. It is a whole-database copy, so it includes sign-in sessions and
the passphrase hash. It never includes the Google Calendar token, which lives only in the
live database row that a restore replaces.

Copy backups somewhere other than the Mac (an external disk or your own cloud drive). They
are not encrypted, so keep them where only you can read them.

## Nightly backups

The worker makes the same backup by itself once a day, at or after `ASSISTANT_BACKUP_HOUR`
(default 3, local time). A Mac asleep then backs up when it next runs. They go to
`ASSISTANT_BACKUP_DIR` (default `data/backups`), named `nightly-<time>.zip`, and the newest
`ASSISTANT_BACKUP_KEEP` (default 14) are kept; backups you made by hand are never deleted.

```sh
# .env: keep a copy off the Mac in iCloud Drive
ASSISTANT_BACKUP_DIR=~/Library/Mobile Documents/com~apple~CloudDocs/assistant-backups
```

`ASSISTANT_BACKUP_DIR=off` turns them off. Settings > Backups shows the folder, the last
backup and its size, and has "Back up now"; Connection health shows a problem when the last
one failed or none has been made for two days (`GET`/`POST /api/v1/maintenance/backups`).
A backup is written under a temporary name and renamed when complete, so a slow cloud folder
never holds a half-written file under a backup's name.

## Restore

Stop the app (API and worker) first, then:

```sh
uv run python -m assistant restore data/backups/backup-<time>.zip
```

Restore checks the archive before it changes anything, and refuses it (changing nothing) if:

- an entry is a link, an absolute path, contains `..`, or is not a database, manifest or blob
  entry;
- the manifest is missing, is not a backup, or lists different files than the archive holds;
- any file's hash does not match the manifest;
- the database fails SQLite's integrity check, or has schema steps this version does not know;
- a file the database references is missing from the archive.

If it passes, the current data is first saved as `data/backups/pre-restore-<time>.zip`, then
the database and stored files are replaced and any newer schema steps are applied. Calendar
access is not restored: reconnect Google Calendar in Settings afterwards.

### Drill

Run this now and then so a real restore is not the first one. It works in a throwaway data
directory and never touches `data/`:

```sh
uv run python scripts/backup-drill.py
```

It creates a workspace with a note and a to-do, runs `assistant backup`, changes the live
data, runs `assistant restore`, and checks the note's stored file and the original to-do came
back and the startup checks pass.

## Export (your data, readable)

Settings > Export (or `POST /api/v1/exports`) runs a background job that writes
`data/exports/export-<job>.zip`, downloadable from `GET /api/v1/exports/<job>/download`. It
holds one JSON file per table with your rows, your stored files, and a manifest with hashes.
It leaves out credentials, sign-in sessions, calendar tokens and events, and retry and queue
bookkeeping; the manifest lists each excluded table and why.

## Deleting a record

`POST /api/v1/deletions` with `target_kind` (`source`, `note`, `thread`, `workspace` or
`reflection`) and `target_id` erases the record and everything built from it in one step:
chunks and search index entries, revisions and their files, messages, recall items and
evidence, provenance links and reminders that pointed at it. Memory records that cited it are
forgotten. Actions and bookmarks that linked to it keep a "no longer available" marker.
Spending records are kept, without any prompt text. A file that came from a source folder is
removed by removing the folder.

What deletion cannot reach, and the reply says so:

- **Exports and backups already written.** Delete those zip files yourself from
  `data/exports` and `data/backups` (and any copies you made).
- **Notes or messages that may quote the deleted material.** The reply lists them under
  `may_quote_it` so you can delete them next.

If work on the record is running at that moment, the deletion is refused with a message to
try again in a minute.

## Housekeeping

Once a day the worker removes stored files that nothing references and that are more than
seven days old (a file is written just before the record that uses it, so newer ones are
left alone), and stale temporary files older than a day.
