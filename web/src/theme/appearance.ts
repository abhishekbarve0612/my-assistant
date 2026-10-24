import { useSyncExternalStore } from "react";

export const THEMES = [
  { id: "desk", name: "Desk", description: "The original ivory and sage desk.", layout: "Quiet sidebar", sample: "A little room to think" },
  { id: "vellum", name: "Vellum", description: "Drafting paper, ink and safety orange.", layout: "Ruled notebook", sample: "Make a clear plan" },
  { id: "cobalt", name: "Cobalt", description: "Technical type with one blue signal.", layout: "Compact workspace", sample: "Find the next step" },
  { id: "brutal", name: "Brutal", description: "Heavy type, hard edges and red.", layout: "Bold slabs", sample: "GET INTO IT" },
  { id: "grid", name: "Grid", description: "Precise cells and a lime highlighter.", layout: "Framed workbench", sample: "Put things in order" },
  { id: "studio", name: "Studio", description: "Serif headlines and forest green.", layout: "Open masthead", sample: "Space for a new idea" },
  { id: "atelier", name: "Atelier", description: "Bookish type and warm amber.", layout: "Centered reading desk", sample: "Follow a thought" },
  { id: "garden", name: "Garden", description: "Soft serif, cream and leaf green.", layout: "Notes in the margin", sample: "Let an idea grow" },
] as const;
export type ThemeId = typeof THEMES[number]["id"];
export type ColorMode = "light" | "dark" | "system";
type Preferences = { theme: ThemeId; mode: ColorMode };
type Snapshot = Preferences & { resolved: "light" | "dark"; persistence: "unchanged" | "saved" | "session" };
export const APPEARANCE_KEY = "assistant:appearance:v1";
const defaults: Preferences = { theme: "desk", mode: "system" };
const listeners = new Set<() => void>();
let snapshot: Snapshot = { ...defaults, resolved: "light", persistence: "unchanged" };
let media: MediaQueryList | undefined;
let users = 0;
let detach: (() => void) | undefined;

function parse(value: string | null): Preferences {
  try {
    const parsed = JSON.parse(value ?? "null");
    return { theme: THEMES.some((theme) => theme.id === parsed?.theme) ? parsed.theme : "desk",
      mode: ["light", "dark", "system"].includes(parsed?.mode) ? parsed.mode : "system" };
  } catch { return defaults; }
}
function apply(preferences: Preferences, persistence = snapshot.persistence) {
  const resolved = preferences.mode === "system" ? (media?.matches ? "dark" : "light") : preferences.mode;
  snapshot = { ...preferences, resolved, persistence };
  const root = document.documentElement;
  root.dataset.skin = preferences.theme;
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
  setTheme: (theme: ThemeId) => save({ theme, mode: snapshot.mode }),
  setMode: (mode: ColorMode) => save({ theme: snapshot.theme, mode }),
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
