# Using the assistant from another Mac or phone

Your other Mac or phone reaches the app on your host Mac through [Tailscale](https://tailscale.com), a private
network made up of only your own devices. The app keeps listening on `127.0.0.1`. Tailscale
gives the Mac an HTTPS address that only your devices can open and forwards requests from
that address to the app. Nothing is published to the internet, and your data stays on the Mac.

Remote access works only while the host Mac is awake and the app is running. Reminders already written
to Google Calendar still arrive when it isn't.

## Open it on another Mac

If the host is already set up with the steps below:

1. Install Tailscale on the other Mac and sign in to the same Tailscale account as the host.
2. Connect Tailscale on both Macs.
3. In the other Mac's browser, open the host's HTTPS address, for example
   `https://my-mac.tail1234.ts.net`. Use the host name configured in `ASSISTANT_PHONE_HOST`;
   despite its name, that setting supports other Macs too.
4. Sign in with the assistant's existing owner passphrase. Bookmark the address.

You do not need to install the assistant, Python, Docker, Ollama or the speech server on the
other Mac. Both devices use the same application and data on the host, so no database sync
is needed. `localhost` on the other Mac refers to that other Mac, not the host.

The devices can be on the same Wi-Fi or different networks, provided Tailscale is connected
and its access rules allow the connection. Use the HTTPS address for microphone access.
The browser on the other Mac may ask for microphone permission.

## How the local services work

The browser sends requests to the assistant over Tailscale. The assistant then contacts
the services on its own host:

- Speech: `127.0.0.1:8880`, for transcription and generated speech.
- Ollama: `127.0.0.1:11434`, for local models and optional search by meaning.
- SearXNG: `127.0.0.1:8888`, for web search through its Docker container.

These are the default addresses; the settings in `.env` determine the actual ones. Keep
them bound to loopback. Only the assistant's web port needs Tailscale Serve; there is no
need to publish the services separately or open router ports. Cloud model requests still
go to the model provider selected in the app.

## Keep the host available

Keep the host Mac awake and connected to the network. Locking the screen is fine; sleep,
closing the laptop lid, stopping the app or disconnecting Tailscale interrupts access.
For extended use, plug the host into power and use macOS battery settings to prevent
automatic sleep on power while the display is off.

For startup at login, the assistant has an optional built-in command:

```sh
uv run python -m assistant autostart install --speech
uv run python -m assistant autostart status
```

Stop any manually started assistant and speech server before installing automatic startup,
so two copies do not compete for the same ports. Keep Docker Desktop or OrbStack running
for SearXNG, and enable its login startup if you want search after a restart. An installed
speech server must be on the command's PATH; see [voice setup](setup.md#10-voice-read-aloud-push-to-talk-and-live-voice).

## One-time setup

1. **Set a passphrase.** Phone access always asks for it:
   `uv run python -m assistant init`.
2. **Install Tailscale** on the host Mac and each other Mac or phone you want to use, and sign
   in to the same account on each one.
3. **Turn on HTTPS for your tailnet.** In the Tailscale admin console, open the DNS settings,
   enable MagicDNS, and then enable HTTPS certificates.
4. **Find the Mac's name.** Run `tailscale status` on the Mac, or look in the admin console.
   The full name looks like `my-mac.tail1234.ts.net`.
5. **Tell the app about that name.** Add it to `.env`, then restart the app:

   ```sh
   ASSISTANT_PHONE_HOST=my-mac.tail1234.ts.net
   ```

   The app won't start with this set until a passphrase exists.
6. **Start serving.** This keeps running in the background, including after a restart:

   ```sh
   tailscale serve --bg 8000
   ```

   `tailscale serve status` shows what is being served, and `tailscale serve --https=443 off`
   stops it.

## Check it

- On the Mac, http://127.0.0.1:8000 opens without a passphrase, as before.
- On the phone, with Tailscale connected, `https://my-mac.tail1234.ts.net` asks for the
  passphrase before it shows anything.
- On the phone, with Tailscale turned off, the address does not open at all.

If the phone shows the app without asking for the passphrase, stop serving at once
(`tailscale serve --https=443 off`) and report it. Every request that comes through Tailscale
must require signing in.

## How the app decides

A request needs a signed-in session in either of these cases:

- it was forwarded by a proxy (it has an `X-Forwarded-For` or `Forwarded` header), or
- it was sent to `ASSISTANT_PHONE_HOST`.

Only a direct request from the Mac to its loopback address skips the passphrase. Sessions
made on the phone last 7 days of inactivity and 30 days at most, as on any other device. Sign
out from Settings to end one.

## Notifications

Reminders and the evening summary can arrive as phone notifications. Turn
them on once on each device, from inside the installed app:

- **Android:** open the address in Chrome, choose *Install app* (or *Add to Home screen*),
  open the installed app, go to Settings, then *Phone notifications*, and tap *Turn on for
  this device*. Allow notifications when asked.
- **iPhone (iOS 16.4 or later):** open the address in Safari, tap Share, then *Add to Home
  Screen*. Open the app from the Home Screen (notifications do not work in a Safari tab),
  then turn them on in Settings the same way.

*Send a test* checks that a device receives them. Quiet hours and the daily limit on action
reminders apply to notifications too. Reminders for personal (Me) goals, routine nudges and
the weekly check-in show only "You have a reminder" on the lock screen; the text appears once
you open the app.

Notifications are signed with a key made on first start in `data/push/vapid.json`. Backups
do not include it. If that file is lost, a new one is made and each phone turns
notifications on again. Signing out on a device turns its notifications off.

## Evening summary

At 18:00 (change it under Me, then Reminders, to any time from 17:00, or leave it empty to
turn it off) the assistant writes a short summary for each workspace you worked in that
day: what you finished, what you moved, and where tomorrow starts. It shows at the top of
Today and arrives as a notification with counts only. A day with no activity gets no
summary. During quiet hours it waits in the app without a notification.
