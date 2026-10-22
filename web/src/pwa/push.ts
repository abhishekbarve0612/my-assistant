// Turning push notifications on and off for this device (V2 task A4).
import { removePushSubscription, savePushSubscription } from "../api/client";

export type PushSupport = "supported" | "needs-install" | "unsupported";

/** iPhone Safari offers push only to an app added to the Home Screen. */
export function pushSupport(env: { window: Window; navigator: Navigator } = { window, navigator }): PushSupport {
  const { window: win, navigator: nav } = env;
  if ("serviceWorker" in nav && "PushManager" in win && "Notification" in win) return "supported";
  if (/iPhone|iPad|iPod/.test(nav.userAgent)) return "needs-install";
  return "unsupported";
}

/** The browser wants the VAPID public key as bytes, not base64url text. */
export function keyBytes(base64url: string): Uint8Array {
  const base64 = base64url.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(base64url.length / 4) * 4, "=");
  const text = atob(base64);
  const bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
  return bytes;
}

/** The service worker, or null when none is running within a few seconds (development). */
async function registration(): Promise<ServiceWorkerRegistration | null> {
  const timeout = new Promise<null>((resolve) => setTimeout(() => resolve(null), 3000));
  return Promise.race([navigator.serviceWorker.ready, timeout]);
}

/** This device's subscription for the current key, if notifications are on here. */
export async function currentSubscription(publicKey: string): Promise<PushSubscription | null> {
  const reg = await registration();
  const subscription = (await reg?.pushManager.getSubscription()) ?? null;
  return subscription && sameKey(subscription, publicKey) ? subscription : null;
}

export class PushSetupError extends Error {}

export async function turnOn(publicKey: string): Promise<void> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    throw new PushSetupError("Notifications are blocked for this app. Allow them in the phone's settings, then try again.");
  }
  const reg = await registration();
  if (!reg) throw new PushSetupError("The installed app isn't ready yet. Reload it and try again.");
  const existing = await reg.pushManager.getSubscription();
  if (existing && !sameKey(existing, publicKey)) await existing.unsubscribe();
  const subscription = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) });
  const { endpoint, keys } = subscription.toJSON();
  if (!endpoint || !keys?.p256dh || !keys.auth) throw new PushSetupError("This browser returned an incomplete subscription.");
  await savePushSubscription({ endpoint, keys: { p256dh: keys.p256dh, auth: keys.auth } });
}

export async function turnOff(subscription: PushSubscription): Promise<void> {
  await removePushSubscription(subscription.endpoint);
  await subscription.unsubscribe();
}

function sameKey(subscription: PushSubscription, publicKey: string): boolean {
  const current = subscription.options?.applicationServerKey;
  if (!current) return true; // older browsers don't report it
  const expected = keyBytes(publicKey);
  const actual = new Uint8Array(current);
  return actual.length === expected.length && actual.every((byte, i) => byte === expected[i]);
}
