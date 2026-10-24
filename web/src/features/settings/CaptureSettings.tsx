import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, addCaptureDevice, listCaptureDevices, revokeCaptureDevice } from "../../api/client";
import type { CaptureDevice } from "../../api/contracts";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Form";
import { Loading, Notice, type NoticeState } from "../../ui/Notice";
import { bookmarklet, storeToken, storedToken, storedDeviceId } from "../capture/bookmarklet";

const deviceName = () => (/iPhone|iPad|Android/.test(navigator.userAgent) ? "Phone" : "Computer");

/** Capture devices and the bookmarklet (V4 task K). */
export function CaptureSettings() {
  const [devices, setDevices] = useState<CaptureDevice[] | null>(null);
  const [ready, setReady] = useState(() => storedToken() !== null);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [extensionKey, setExtensionKey] = useState<string | null>(null);
  const [showKey, setShowKey] = useState(false);
  const extensionId = useRef<string | null>(null);
  const link = useRef<HTMLAnchorElement>(null);
  const code = bookmarklet(window.location.origin);

  // React refuses javascript: links in JSX, so the bookmarklet's address is set directly.
  useEffect(() => { link.current?.setAttribute("href", code); }, [code, ready]);

  const load = useCallback(async () => {
    setNotice(null);
    try {
      const available = await listCaptureDevices(); setDevices(available);
      const currentId = storedDeviceId();
      if (currentId && !available.some((device) => device.id === currentId)) { storeToken(null); setReady(false); }
    } catch (failure) {
      setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't load capture devices.", action: { label: "Retry", run: () => void load() } });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const setUp = async () => {
    setBusy(true); setNotice(null);
    try {
      const made = await addCaptureDevice(deviceName());
      storeToken(made.token, made.id); setReady(storedToken() === made.token);
      await load();
      if (storedToken() !== made.token) setNotice({ message: "This browser couldn't keep the capture key. Enable site storage and set up this device again." });
    } catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't set up capture." }); }
    finally { setBusy(false); }
  };

  // The extension keeps its own key, shown here once to paste into its options.
  const setUpExtension = async () => {
    setBusy(true); setNotice(null);
    try {
      const made = await addCaptureDevice("Chrome extension");
      extensionId.current = made.id; setShowKey(false); setExtensionKey(made.token);
      await load();
    } catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't make a key." }); }
    finally { setBusy(false); }
  };

  const copyKey = async () => {
    if (!extensionKey) return;
    setNotice(null); setStatus("");
    try { await navigator.clipboard.writeText(extensionKey); setStatus("Key copied. Paste it in the extension's options."); }
    catch { setNotice({ message: "Couldn't copy. Choose Show capture key, then select and copy it." }); }
  };

  const revoke = async (device: CaptureDevice) => {
    setBusy(true); setNotice(null);
    try {
      await revokeCaptureDevice(device.id);
      if (device.id === storedDeviceId()) { storeToken(null); setReady(false); }
      if (device.id === extensionId.current) { extensionId.current = null; setExtensionKey(null); setShowKey(false); }
      await load();
      setStatus(`${device.name} can't capture any more.`);
    } catch (failure) { setNotice({ message: failure instanceof ApiError ? failure.message : "Couldn't revoke that." }); }
    finally { setBusy(false); }
  };

  const copy = async () => {
    setNotice(null); setStatus("");
    try { await navigator.clipboard.writeText(code); setStatus("Copied. Make a bookmark and paste this as its address."); }
    catch { setNotice({ message: "Couldn't copy. Drag the link to your bookmarks instead." }); }
  };

  if (!devices) return notice ? <Notice notice={notice} /> : <Loading />;
  return <>
    <Notice notice={notice} />
    <span className="save-status" role="status">{status}</span>
    {ready
      ? <div className="capture-setup">
        <p>Drag this link to your bookmarks bar: <a ref={link} className="bookmarklet" onClick={(e) => e.preventDefault()}>Save to assistant</a>. On a phone, copy it and paste it as a bookmark's address.</p>
        <div className="form-actions"><Button type="button" variant="outline" onClick={() => void copy()}>Copy bookmarklet</Button></div>
        <p className="muted">It sends only the page's address, title and text (or what you selected) to this app, and shows you a preview before anything is saved. Video players and protected frames aren't captured.</p>
      </div>
      : <div className="form-actions"><p className="muted">Not set up in this browser.</p>
        <Button type="button" variant="outline" busy={busy} onClick={() => void setUp()}>Set up this device</Button></div>}
    <div className="capture-setup">
      <h3>Chrome extension</h3>
      <p className="muted">One click or a right-click on a selection, with no pop-up. Load the <code>extension</code> folder in Chrome (chrome://extensions, Developer mode, Load unpacked), then paste a key in its options.</p>
      {extensionKey
        ? <><p>Key for the extension (shown once). Copy it before leaving this page.</p>
          <Field label="Extension capture key"><input type={showKey ? "text" : "password"} value={extensionKey} readOnly autoComplete="off" spellCheck={false} /></Field>
          <div className="form-actions"><Button variant="outline" aria-pressed={showKey} onClick={() => setShowKey((value) => !value)}>{showKey ? "Hide capture key" : "Show capture key"}</Button><Button type="button" variant="outline" onClick={() => void copyKey()}>Copy key</Button></div></>
        : <div className="form-actions"><Button type="button" variant="outline" busy={busy} onClick={() => void setUpExtension()}>Set up the Chrome extension</Button></div>}
    </div>
    {devices.length > 0 && <ul className="plain-list" aria-label="Capture devices">{devices.map((d) => <li key={d.id} className="form-actions">
      <span>{d.name}, added {new Date(d.created_at).toLocaleDateString()}{d.last_used_at ? `, last used ${new Date(d.last_used_at).toLocaleDateString()}` : ""}</span>
      <Button type="button" variant="ghost" busy={busy} onClick={() => void revoke(d)}>Revoke</Button>
    </li>)}</ul>}
  </>;
}
