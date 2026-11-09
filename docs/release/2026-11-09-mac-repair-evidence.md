# Mac audio, Reading Focus and code display repair

Version 0.1.1 / build 2 supersedes the first personal Mac build. Candidate artifacts are
under `dist/macos/2026-11-09-repaired/`. Existing settings, Keychain item names, data paths
and managed-service ports are unchanged.

## Diagnosis and corrections

- The installed speech log reported `ffmpeg not found!` when producing MP3. The app
  listened on port 8000 and its managed MLX Audio service on 8880; neither 8080 nor 880
  had a listener. The first release checked direct WAV synthesis, which bypassed the
  interface's MP3 route. Bundle portable FFmpeg and FFprobe, prepend Resources/bin to
  the supervised runtime PATH, and fail early with an actionable message if missing.
  FFprobe is also needed for browser microphone WebM/M4A decoding. No port change.
- Conversation Reading Focus now reports its canonical state to the native wrapper
  through a main-frame, exact-local-origin, boolean-only message. Reading Focus and
  full screen hide the native header; windowed Reading Focus also hides titlebar
  controls. Native View menu exits and standard full-screen/Settings shortcuts remain.
  Navigation, failure and service restart reset Reading Focus. Physical display
  obstructions retain their necessary inset.
- The reported saved Java example had no code fences: the model emitted an annotated
  Java class as a nested list item. Inline annotation coloring did not remove fences.
  The renderer recognizes complete, balanced, multiline annotated Java declarations
  in that specific malformed shape and uses the existing inert, copyable code block.
  Ordinary annotation prose, incomplete examples and already-fenced code retain their
  existing behavior. Stored messages and provider prompts are unchanged.

## Portable audio tools

FFmpeg 9.0 comes from the `imageio-ffmpeg==0.8.1` macOS arm64 wheel on PyPI, with its
full GPLv2 terms from the official FFmpeg n9.0 tree. Executable SHA256:
`591260c945d0eef150e3bf82b0ef988bd36a9cecc18ff05d6679617159f0a95e`.

FFprobe 9.0 is compiled from the [official n9.0 source](https://github.com/FFmpeg/FFmpeg/tree/n9.0),
downloaded from GitHub's tag archive. Source archive SHA256:
`d97647ace36a307f17ba2bca052d68937487bed8682e1eb9b6737076a9c442b7`.
The local binary SHA256 before app signing is
`89a1a570f31b246a40f7496ea84ed0333a313224e93921399bdfbd0aca56eb42`.
Its default license is LGPLv2.1-or-later; license and build/version output accompany
each tool under Resources/licenses. Build flags:

```sh
./configure --disable-shared --enable-static --disable-doc --disable-debug \
  --disable-autodetect --disable-network --disable-everything --disable-programs \
  --enable-ffprobe --enable-avformat --enable-avcodec --enable-avutil \
  --enable-protocol=file,pipe --enable-demuxer=aac,aiff,flac,matroska,mov,mp3,ogg,wav \
  --enable-parser=aac,flac,mpegaudio,opus,vorbis \
  --enable-decoder=aac,alac,flac,mp3,opus,vorbis,pcm_s16le,pcm_s24le,pcm_f32le
make -j4 ffprobe
```

Both tools' `otool -L` output contains only Apple system libraries/frameworks. The
builder rejects external dynamic dependencies rather than inheriting Homebrew paths.

## Review and verification

Independent review identified the need to include FFprobe as well as FFmpeg, and to
skip the native packaging executable test on non-Mac hosts or hosts without developer
tools. Both corrections are included. No further required findings were reported in
the native chrome bridge or Java recovery changes.

The missing-codec startup regression, packaged codec discovery test, native PATH test,
Reading Focus bridge regression and saved Java example regression were observed failing
before their corresponding fixes and passing afterward. Native core and chrome state/
origin executable tests pass. TypeScript and the production web build pass.

- Full web regression: **155 files / 760 tests passed**, with Node's experimental Web
  Storage disabled for the existing jsdom setup. Production build retains its existing
  500 kB bundle warning.
- Actual native focus-controller regression passed pending-start cancellation, task
  polling, break and task completion against a disposable local server.
- Final app: **480 nested native components** and the app signed and verified.
- Packaged clean-environment acceptance passed backend startup, immediate restart with
  a keep-alive connection, abrupt controller-death cleanup, bundled English tokenizer,
  actual UI-route MP3 synthesis and decoding, and WebM/M4A decoding through MLX Audio.
  All data was disposable; no paid model calls were made. The revised MP3 check failed
  against the original 0.1.0 bundle before passing against 0.1.1.
- ZIP content, bundled codec licenses, source hashes and archive SHA256 checked.
  Archive SHA256: `5b4062a646bee40127835f226efb21446024e105f384098f27f43f92cb3a00ba`.
- Changed Python files pass Ruff and formatting checks; `git diff --check` passes.

- Full Python suite: **1,431 passed, 2 skipped** in 413.68 seconds. Local-network
  fixtures ran with test-server access. The first collection attempt used the shared
  editable installation's checkout; rerunning with this worktree's `PYTHONPATH=src`
  selected the intended implementation. No source changes in the original checkout.

## Installed-app acceptance

After candidate verification, quit the installed app and observed its listeners stop.
Copied the complete signed candidate into a staging bundle, verified its signature,
retained the old application under the release's `previous/` folder, and replaced
`/Applications/Personal Assistant.app`. The settings file's SHA256 was identical before
and after replacement. No application data directory or Keychain item was changed.

The first updated launch waited in `SecItemCopyMatching` for macOS Keychain access.
The owner approved the prompt; the app then started its backend on **8000** and managed
speech on **8880**. A synthetic phrase through the installed app's actual
`/api/v1/voice/speak` MP3 route returned **47,276 bytes**, decoded locally into **2.95
seconds** of PCM audio. No user conversation was sent or modified by that check.

Observed the affected saved conversation in the installed app: the Java sketch displays
as an indented code block with the existing Copy code control. Reading Focus hides the
native header/titlebar controls in windowed mode; Shift-Command-E restores both the web
conversation controls and native header/window buttons. Full screen hides the header.
Restored the app to full-screen Reading Focus on the repaired example. macOS's physical
camera/menu area remains reserved; its system status indicator is outside this app's
content. No other applications were blocked, no message was generated, and no system
Focus/notification permissions were changed during these visual checks.

CodeGraph indexing also completed after the owner's explicit approval: **1,061 files,
17,451 nodes and 15,946 edges**. The default optimizing WebAssembly parser ran out of
memory; indexing succeeded with V8's baseline-only WebAssembly mode.
