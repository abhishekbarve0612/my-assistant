# Assistant IDE link (VS Code and Cursor)

Lets your assistant's tutor and interviewer read one practice folder while you work in it,
instead of you pasting code into the chat. It checks a step or a class when you ask, puts the
reviewer's notes on your lines, and offers a nudge (a question, never the answer) when you
seem stuck. It works in VS Code, Cursor, Windsurf and other VS Code-based editors.

## Install

1. Build the package (no npm needed): `python3 scripts/package_vsix.py`. It writes
   `assistant-ide-link-1.0.0.vsix` next to this file.
2. In VS Code or Cursor: Command Palette > **Extensions: Install from VSIX...** and pick it.
3. In the assistant, open **Settings > Editors > Pair an editor**. It shows a code like
   `K7Q2-M9XP` for ten minutes.
4. In the editor: Command Palette > **Assistant: Pair with the assistant**, type the code.

## Use

1. Start a workshop, a DSA session or an interview in the assistant (or open a study chat).
2. Open your practice folder in the editor and run **Assistant: Link this folder**. Pick the
   session. The status bar shows **Assistant: linked**.
3. Work. The **Tutor** panel (the `<>` icon in the activity bar) shows the step, the files it
   asks for (ticked as you create them), the last check and a chat with the tutor.
4. **Check this step** (panel button or Command Palette), **Ask the assistant to check
   ParkingSpot** (the link above each class), or select lines and right-click > **Check this
   class (or the selected lines)**. Notes appear on your lines as hints, marked "assistant".
5. Right-click a selection > **Ask the assistant about this** to ask about a few lines.
6. Click the status bar to pause or unlink. Paused, nothing is read.

In an interview linked "at the end" (DSA rounds by default), the interviewer sees nothing
until you check, which means "I'm done". LLD rounds are shared as you go, like CoderPad.

## What it reads and sends

Only the folder you linked, and only while it's linked and not paused:

- the file names in it, and the text of files when you save (plus the file you're in after
  20 seconds without typing, unsaved);
- the editor's errors and warnings for those files;
- once a minute, counts (edits, idle time, long pastes in interviews) and stuck signals:
  idle in a focused file for a few minutes, the same error over three saves, or rewriting the
  same lines. Never keystrokes.

Never sent: `.env` files, keys and certificates, `node_modules`, build output, binaries,
files over 200 KB, and anything your `.gitignore` lists. The assistant checks the same list
again when the files arrive. Everything goes to the assistant on this Mac
(`http://127.0.0.1:8000`) with the editor's key, which lives in the editor's secret storage.
Unpair the editor in Settings at any time.

**It never changes your files.** It has no code that edits, saves, creates, renames or
deletes a file, and `test/readonly.test.js` fails if any appears.

If Copilot or Cursor Tab completions are on in a linked folder, it warns once: for practice,
turn them off for that folder so the code is yours.

## Settings

- `assistant.appUrl`: the assistant's address (default `http://127.0.0.1:8000`).
- `assistant.idleSeconds`: how long after you stop typing the open file is sent (default 20).
- `assistant.warnAboutAiCompletions`: the one-time warning above (default on).

Nudge timing (minutes before an offer, offers per hour, on or off) is set in the assistant's
Settings > Editors.

## Other editors

Zed, IntelliJ and others don't need this extension: in the assistant, link a **watched
folder** by its path. It reads saved files only (no errors list, no stuck signals), and you
ask for checks from the app.

## Development

- `node --test test/`: filter parity with the app, stuck signals, the client, and the
  read-only guard.
- `ASSISTANT_URL=http://127.0.0.1:8765 node scripts/e2e.js`: drives the extension against a
  running (throwaway) assistant with a stand-in editor: pair, link, sync, errors, check,
  pause, unlink.
