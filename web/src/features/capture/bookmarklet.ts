/** The capture bookmarklet and the device's capture token (V4 task K). */

export const TOKEN_KEY = "assistant.captureToken";
const DEVICE_KEY = "assistant.captureDevice";
export const READY = "assistant-capture-ready";
export const CAPTURE = "assistant-capture";

export function storedToken(): string | null {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}

export function storedDeviceId(): string | null {
  try { return localStorage.getItem(DEVICE_KEY); } catch { return null; }
}

export function storeToken(token: string | null, deviceId?: string) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_KEY, token);
      if (deviceId) localStorage.setItem(DEVICE_KEY, deviceId);
      else localStorage.removeItem(DEVICE_KEY);
    } else { localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(DEVICE_KEY); }
  } catch { /* storage may be unavailable */ }
}

/**
 * The bookmarklet for an app at `origin`. It carries no secret: it opens the app's capture page
 * and, once that page says it is ready, hands it the page's address, title and text (the
 * selection, or the page's readable text) by postMessage, addressed to the app's origin only.
 * It reads nothing else: no cookies, no form fields, no storage.
 */
export function bookmarklet(origin: string): string {
  const app = JSON.stringify(origin);
  const code = `(()=>{const A=${app};const s=String(getSelection()||"").trim();`
    + `const r=document.querySelector("article")||document.querySelector("main")||document.body;`
    + `const d={type:"${CAPTURE}",url:location.href,title:document.title,text:s||r.innerText,selection:!!s};`
    + `const w=open(A+"/capture","assistant-capture","width=560,height=700");`
    + `if(!w){alert("Allow pop-ups here to capture this page.");return}`
    + `const f=e=>{if(e.source===w&&e.origin===A&&e.data==="${READY}"){w.postMessage(d,A);removeEventListener("message",f)}};`
    + `addEventListener("message",f)})()`;
  return `javascript:${encodeURIComponent(code)}`;
}
