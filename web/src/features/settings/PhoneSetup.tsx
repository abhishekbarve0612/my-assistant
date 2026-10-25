/** Device observations are deliberately separate from instructions that require an owner check. */
export function PhoneSetup() {
 const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname);
 return <section className="settings-section" aria-labelledby="settings-phone-setup">
 <h2 id="settings-phone-setup" tabIndex={-1}>Phone setup</h2>
 <p className="section-intro">Use the app from your phone while your Mac is awake and the assistant is running. Google Calendar reminders already written to your calendar can arrive while the Mac sleeps.</p>
 <p><strong>Verified on this device:</strong> this app opened at <code>{window.location.origin}</code>. {window.location.protocol === 'https:' ? 'This address uses HTTPS.' : 'This address does not use HTTPS.'} {loopback && 'This loopback address only reaches this device; your phone needs the Mac’s private HTTPS address.'}</p>
 <p className="muted">Opening this page does not verify phone reachability, private network access, login protection or notification delivery.</p>
 <details className="owner-settings-disclosure" id="phone-setup-instructions"><summary>Phone setup instructions</summary>
 <ol><li>On the Mac, set a passphrase with <code>uv run python -m assistant init</code>.</li>
 <li>Install <a href="https://tailscale.com" target="_blank" rel="noreferrer">Tailscale</a> on the Mac and phone, using the same account. Enable MagicDNS and HTTPS certificates in its DNS settings.</li>
 <li>Find the Mac’s full name with <code>tailscale status</code>. Set <code>ASSISTANT_PHONE_HOST=your-mac.your-tailnet.ts.net</code> in the app’s <code>.env</code>, restart the app, then run <code>tailscale serve --bg 8000</code>.</li>
 <li>On the phone, open the Mac’s HTTPS address. Check that it asks you to sign in, and that the address is unreachable with Tailscale off. This is an owner check, not a verified status here.</li>
 <li>On iPhone, use Safari’s Share → Add to Home Screen, then open the installed app. On Android, choose Install app or Add to Home screen in Chrome.</li>
 <li>Choose your reminder channel: <a href="#settings-phone-notifications">Phone notifications</a> (turn on explicitly, then send a test), or <a href="#settings-google-calendar">Google Calendar</a> for reminders while the Mac sleeps.</li></ol>
 </details></section>;
}
