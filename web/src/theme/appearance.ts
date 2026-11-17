import { useSyncExternalStore } from "react";

/** Three styles shape the whole app: navigation, Today, colors and personality. Each has a light and a dark side. */
export const STYLES = [
  { id: "rooms", name: "Rooms", description: "Warm colored rooms and one clear next step." },
  { id: "companion", name: "Companion", description: "A calm friend in the middle who offers a few choices." },
  { id: "desk", name: "Desk", description: "Your day as cards on a desk, with handwritten touches." },
] as const;
export type StyleId = typeof STYLES[number]["id"];
export type ColorMode = "light" | "dark" | "system";
type Preferences = { style: StyleId; mode: ColorMode };
type Snapshot = Preferences & { resolved: "light" | "dark"; persistence: "unchanged" | "saved" | "session" };
export const APPEARANCE_KEY = "assistant:appearance:v1";
const defaults: Preferences = { style: "rooms", mode: "system" };
const listeners = new Set<() => void>();
let snapshot: Snapshot = { ...defaults, resolved: "light", persistence: "unchanged" };
let media: MediaQueryList | undefined;
let users = 0;
let detach: (() => void) | undefined;

function parse(value: string | null): Preferences {
  try {
    const parsed = JSON.parse(value ?? "null");
    // Saved choices from before styles existed (the old color themes) open in Rooms.
    return { style: STYLES.some((item) => item.id === parsed?.style) ? parsed.style : "rooms",
      mode: ["light", "dark", "system"].includes(parsed?.mode) ? parsed.mode : "system" };
  } catch { return defaults; }
}
function apply(preferences: Preferences, persistence = snapshot.persistence) {
  const resolved = preferences.mode === "system" ? (media?.matches ? "dark" : "light") : preferences.mode;
  snapshot = { ...preferences, resolved, persistence };
  const root = document.documentElement;
  root.dataset.skin = preferences.style;
  root.dataset.mode = resolved;
  root.style.colorScheme = resolved;
  // The browser toolbar follows the selected surface; imported documents keep their own styling.
  const paper = getComputedStyle(root).getPropertyValue("--paper").trim();
  if (paper) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", paper);
  listeners.forEach((listener) => listener());
}
function save(preferences: Preferences) {
  let persistence: Snapshot["persistence"] = "saved";
  try { localStorage.setItem(APPEARANCE_KEY, JSON.stringify(preferences)); } catch { persistence = "session"; }
  apply(preferences, persistence);
}
export const appearanceStore = {
  subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
  getSnapshot: () => snapshot,
  setStyle: (style: StyleId) => save({ style, mode: snapshot.mode }),
  setMode: (mode: ColorMode) => save({ style: snapshot.style, mode }),
  start() {
    if (users++ === 0) {
      media = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : undefined;
      let preferences = defaults;
      try { preferences = parse(localStorage.getItem(APPEARANCE_KEY)); } catch { /* Current session still works. */ }
      apply(preferences, "unchanged");
      const systemChanged = () => { if (snapshot.mode === "system") apply(snapshot); };
      const storageChanged = (event: StorageEvent) => {
        if (event.key === APPEARANCE_KEY || event.key === null) apply(parse(event.newValue), "unchanged");
      };
      media?.addEventListener("change", systemChanged);
      window.addEventListener("storage", storageChanged);
      detach = () => { media?.removeEventListener("change", systemChanged); window.removeEventListener("storage", storageChanged); };
    }
    let released = false;
    return () => { if (!released) { released = true; if (--users === 0) { detach?.(); detach = undefined; } } };
  },
  reset() { detach?.(); detach = undefined; users = 0; media = undefined; apply(defaults, "unchanged"); },
};
export const useAppearance = () => useSyncExternalStore(appearanceStore.subscribe, appearanceStore.getSnapshot);
