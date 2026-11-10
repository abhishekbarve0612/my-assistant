# Personal Assistant for Mac

This personal build is for Apple Silicon and macOS 26 or later. It bundles its Python,
web client and MLX Audio dependencies; using it requires neither Terminal nor Node/uv.
FFmpeg and FFprobe are included for speech output and browser microphone recordings.
Local speech models download separately on first use (roughly 2 GB) and use the ordinary
Hugging Face cache. Ollama, Tailscale, Docker search engines and third-party accounts remain
optional external integrations.

## Open and configure

Open Personal Assistant.app. You may move the whole app to Applications. Use Settings
from the app's top bar, the menu bar icon, or Command-comma. The sidebar combines the
existing Assistant settings with Mac startup, keys/models, local voice, connections,
storage and advanced configuration. Native Focus is available from the top bar,
Command-Shift-F, and Settings → Focus and notifications.

New installations use `~/Library/Application Support/Personal Assistant/data`. Existing
conversations are never silently moved. To use the previous installation:

1. Stop its assistant and local speech processes, including any old login agents.
2. Choose **Import .env** and select that project's configuration file. It changes an
   unsaved draft and resolves paths against the old project; it does not edit the file.
3. Review the data folder and model mode, then **Apply and restart**. Live mode resumes
   background/queued model work using existing spending limits. Do not run two versions
   against the same data folder. New CLI builds cooperate with the desktop data lock;
   older CLI builds must be stopped explicitly.

Keys are stored in macOS Keychain. Nonsecret settings are in Application Support's
`settings.json`, with private file permissions. Clearing a key removes it on Apply.
If Keychain is locked, unlock it and retry. Local ad-hoc rebuilds may trigger a Keychain
access prompt because their signature changes.

Choose Speech service **Local** in Local voice, and leave **Manage local voice** on in
Mac and startup. The app starts and supervises the bundled server. To use an already
running/custom server, turn Manage local voice off and set its address. An occupied port
is reported; the app never kills or silently adopts another installation's server.
Voice server ready means its API is ready; models may still be loading on first use.

Conversation Reading Focus hides the native application header and titlebar. Full screen
also hides the application header. Use **View → Exit Reading Focus** (Shift-Command-E)
or the conversation menu to leave Reading Focus, Control-Command-F to toggle full screen,
and Command-comma for Settings. macOS may reserve space for a physical camera notch.

Closing a window keeps the app and enabled services running. **Quit Personal Assistant**
stops its owned processes. **Start at login** is an explicit preference and may also need
approval in macOS Login Items. The Mac must be awake for background work and phone access.

## Focus that follows your task

Choose an accepted/in-progress task or a timer-only interval, the focused-app time goal,
and the apps you need. Reminder mode nudges in the optional floating strip and menu bar;
Mac notifications can be enabled explicitly. Guard mode brings Assistant forward after
switching to a non-allowed regular app. Its confirmation explains the effect before it
starts. Finder, System Settings, Activity Monitor and Terminal always remain available.

A linked task releases the guard only when it is marked completed in Assistant. Reaching
the time goal is a review point, not task completion. A timer-only interval ends at its
time goal. Task deletion, dropping/deferment, inaccessible status, backend restart or a
data-folder change suspends enforcement. Recovery requires explicit Resume. Sessions
never silently restart at login.

**Take a 5-minute break** pauses the guard; the break reminder does not automatically
resume it. **Emergency stop** in the focus window, floating strip or menu bar releases
it immediately without marking a task completed. Quit also ends it.

The timer counts sampled foreground time in Assistant and selected work apps, pauses
after five minutes of inactivity and during sleep/breaks, and caps delayed timer samples.
It does not prove productive work or task quality. No URLs, window titles, screenshots
or app-switch history are stored. Notifications use generic text, not task titles.

Guard is an app-level commitment aid, not a tamper-proof OS app/website blocker. Allowed
browsers permit all websites. Other Spaces, system controls or quitting can bypass it.
For notification filtering, configure a [Study Focus](https://support.apple.com/guide/mac-help/mchl613dc43f/26/mac/26).
For stronger app/website time limits, use [macOS Screen Time](https://support.apple.com/guide/mac-help/mchlca5139d2/26/mac/26).
The app does not alter either system configuration. The floating strip is a native app
panel below the screen's visible top edge, not Apple's Dynamic Island.

## Updating without a rebuild

The app runs a copy of the code frozen inside it, so a `git pull` changes nothing until the
whole app (about 450 MB) is rebuilt. Development mode runs the app from your checkout instead:

```sh
scripts/mac_dev_mode.sh on          # run this checkout; add a path to use another one
npm --prefix web run build          # after web changes: the interface is served from web/dist
scripts/mac_dev_mode.sh off         # back to the copy inside the app
scripts/mac_dev_mode.sh status
```

Restart services from the menu bar after switching. The menu bar shows "Development mode: path"
while it is on, and the app falls back to its own copy if the checkout moves. The Python
packages stay the ones the app was built with, so a new dependency in `pyproject.toml` still
needs a rebuild.

## Recovery and building

Use **Open logs** or **Restart services** from the menu bar. Port conflicts leave the
other installation intact. The app verifies a per-launch instance token before opening
its interface. Service supervisors terminate whole owned process groups after native
app death. Configuration changes restart services explicitly; save unfinished work first.
Logs are in `~/Library/Application Support/Personal Assistant/Logs/`: `backend.log`
and `speech.log`. The default local speech address is `http://127.0.0.1:8880/v1`.

Build from resolved, matching standalone-Python backend/speech environments:

```sh
npm --prefix web run build
python scripts/build_macos.py --output /path/to/new-output-directory \
  --ffmpeg-binary /path/to/portable-arm64-ffmpeg --ffmpeg-license /path/to/ffmpeg-license \
  --ffprobe-binary /path/to/portable-arm64-ffprobe --ffprobe-license /path/to/ffprobe-license
python scripts/smoke_macos.py '/path/to/Personal Assistant.app' --voice
python scripts/test_macos_focus.py
```

The builder uses an allowlist, excludes `.env`, databases, credentials and editable
checkout paths, checks relative runtime links, signs nested native components, and emits
an app plus ZIP. Default signing is ad-hoc for this personal local build; it is not a
Developer ID signed/notarized public release and includes no automatic updater.
Both codec executables must depend only on Apple system libraries; Homebrew-linked
binaries are rejected. The voice smoke checks the same MP3 endpoint the interface uses,
decodes its response, and checks WebM/M4A input decoding under the bundled runtime.
