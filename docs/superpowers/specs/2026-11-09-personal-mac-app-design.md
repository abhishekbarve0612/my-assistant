# Personal Mac app

The owner selected the self-contained personal Mac app and authorized the build on 9 November 2026. Preserve the existing web interface and Python domain services. No App Store release, paid model evaluation, or automatic replacement of the existing installation is included.

## Experience

Assistant.app opens a native Mac window containing the existing interface. Closing a window leaves the menu bar controller, API, worker and enabled speech service running; Quit Assistant stops owned services. A Settings window combines the existing assistant settings with native Mac startup, connections/keys, voice-server, storage and advanced runtime settings. Normal operation requires no shell, Python, Node or uv installation.

Start at login is an explicit switch using SMAppService.mainApp. Login launch stays in the menu bar. Microphone permission is requested through the normal macOS/WebKit permission flow, exclusively for the app's own main-frame origin. External links open in the default browser; downloads and file inputs work. Existing browser/phone access stays available while the Mac is awake.

## Ownership and configuration

Bundle the built web client, backend/resources, a relocatable Python runtime and an independent speech environment (including MLX, Kokoro/Whisper dependencies and licenses). Models are downloaded on first use into the owner's cache, outside the app. The first personal artifact targets Apple Silicon, macOS 26 or later: the installed MLX wheel requires macOS 26. Older Mac support requires separately resolving and testing compatible wheels.

Store nonsecret configuration and logs under ~/Library/Application Support/Personal Assistant, and credentials in one macOS Keychain item. Send combined configuration to child processes over stdin; never write credentials into the bundle, ordinary preferences or logs. Schema-driven native forms cover every supported runtime setting, excluding app-owned binding/static-resource paths. Validate before saving. Apply changes by explicitly restarting services, with draft/error recovery. Existing database-backed preferences retain their current owner.

New installations use a private Application Support data directory. Existing data is reused only after the owner chooses its folder. Importing a project .env previews and saves settings, resolves relative paths against that project, and does not edit the source file. Existing credentials migrate to Keychain. Never silently take over a running server or send model requests during setup.

## Lifecycle and failure handling

Use exactly one controller per application-support directory and one app backend per selected data directory. Native controller supervises API/worker and optional local speech, with bounded crash retries and visible errors. On app death, children detect parent death and exit; on quit or restart, terminate only owned processes and wait before replacement. Probe readiness and verify an instance token before loading the local app; a port occupied by another installation produces actionable recovery, never a silent attachment.

Voice starts automatically when local speech is selected. A custom server URL is treated as externally managed; do not stop somebody else's server. Voice failures do not stop text chat. Show preparing/downloading versus ready honestly; server readiness does not certify models already downloaded. Keep speech processes stopped when disabled.

Independent review corrections: managed voice is an explicit switch and requires a loopback URL. An occupied voice port is reported without adopting its server. Import only changes an unsaved draft; Apply and restart explicitly resumes live background work. Newly built CLI entry points cooperate with the same data lock; adoption of a folder used by an older CLI requires the owner to stop it first. Save validated merged settings transactionally with rollback on Keychain/preferences failure. Supervisors reap whole child process groups after native-controller death.

## Verification and delivery

Test configuration schema/validation, secret boundaries, .env import, exclusive data locks, parent cleanup, child shutdown/restart and bundle relocation. Build a real .app and archive, verify its contents exclude personal data/keys and external runtime links, smoke-test its bundled API and speech dependencies, compile native controller and exercise UI where available. Run existing Python and web regressions. Record limits including ad-hoc local signing (no Developer ID/notarization), voice model download requirements and any unverified native permission/login behavior. Deliver artifact paths and concise opening instructions.

## Owner addition: Mac focus features

The owner requested Mac-first notifications, a Dynamic Island-like status surface, focus/screen-use restrictions, and an option that resists switching until work is completed. Implement a native menu bar focus session, an optional nonactivating floating status strip positioned below the screen's safe area, and opt-in macOS notification permission for focus updates. The strip is an app-owned panel, not Apple's Dynamic Island.

Select one accepted/in-progress app task; a timer-only session is also available and must never claim task completion. Poll the ordinary loopback actions API read-only and release the guard only after the linked task's state is explicitly completed. A deleted/dropped/deferred or inaccessible task suspends the guard with an explanation; it must not claim successful completion or trap the owner. Ending a timer is a review point, not proof of work. The guard may continue after the timer until task completion or an explicit override; a timer-only session ends at the timer. Do not create or complete tasks automatically.

Let the owner choose allowed work applications using names and an app picker. Offer Reminder and Guard modes: Reminder displays a nudge; Guard uses workspace activation notifications to bring Assistant forward after switching to a disallowed regular app. System Settings, Finder, emergency tools and the app itself stay available; Quit and Emergency stop always work. The feature is explicit and session-scoped, never silently restored on login. Do not kill apps, intercept system shortcuts, change Screen Time/Focus configuration, install a privileged helper, or request Accessibility/Screen Recording access. Allowlisted browsers permit all their sites; explain that limitation. No hard tamper-proof blocking is claimed.

Count only non-idle foreground time in allowed work apps; suspend counting during sleep, inactive user sessions and breaks. This is focused-app time, not evidence that a task was accomplished. Store no window titles, URLs, screenshots or detailed app-switch history. Show a break control and explicit emergency exit in the native session panel. Recommend a user-configured Study Focus for notification filtering and Screen Time limits for stronger app/website limits; link to Apple's setup guides, without changing global settings.
