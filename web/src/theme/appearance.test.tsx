// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AppearanceSettings } from "./AppearanceSettings";
import { appearanceStore, APPEARANCE_KEY, STYLES } from "./appearance";

afterEach(() => { cleanup(); localStorage.clear(); appearanceStore.reset(); vi.unstubAllGlobals(); });
function setup(dark = false) {
  // jsdom omits CSS.escape, which native-radio keyboard simulation needs.
  vi.stubGlobal("CSS", { escape: (value: string) => value.replace(/[^a-zA-Z0-9_-]/g, "\\$&") });
  const media = new EventTarget() as MediaQueryList;
  Object.defineProperty(media, "matches", { value: dark, writable: true });
  vi.stubGlobal("matchMedia", () => media);
  return media;
}
it("restores a validated style and applies system changes only in system mode", () => {
  const media = setup(true);
  localStorage.setItem(APPEARANCE_KEY, JSON.stringify({ style: "companion", mode: "system" }));
  const stop = appearanceStore.start();
  expect(document.documentElement.dataset.skin).toBe("companion");
  expect(document.documentElement.dataset.mode).toBe("dark");
  act(() => { Object.defineProperty(media, "matches", { value: false }); media.dispatchEvent(new Event("change")); });
  expect(document.documentElement.dataset.mode).toBe("light");
  appearanceStore.setMode("dark");
  media.dispatchEvent(new Event("change"));
  expect(document.documentElement.dataset.mode).toBe("dark");
  stop();
});
it("keeps style and mode in sync with another tab and safely resets invalid or old storage", () => {
  setup(); const stop = appearanceStore.start();
  const change = (newValue: string | null) => window.dispatchEvent(new StorageEvent("storage", { key: APPEARANCE_KEY, newValue }));
  change(JSON.stringify({ style: "desk", mode: "dark" }));
  expect(document.documentElement.dataset.skin).toBe("desk");
  expect(document.documentElement.dataset.mode).toBe("dark");
  change('{"style":"untrusted", "mode":"invalid"}');
  expect(document.documentElement.dataset.skin).toBe("rooms");
  expect(document.documentElement.dataset.mode).toBe("light");
  change(JSON.stringify({ theme: "cobalt", mode: "light" }));
  expect(document.documentElement.dataset.skin).toBe("rooms");
  stop();
});
it("offers the three styles with keyboard radio selection and reports device persistence", async () => {
  setup(); const stop = appearanceStore.start(); render(<AppearanceSettings />);
  expect(screen.getAllByRole("radio")).toHaveLength(STYLES.length + 3);
  await userEvent.click(screen.getByRole("radio", { name: /^Companion/ }));
  expect(document.documentElement.dataset.skin).toBe("companion");
  await userEvent.keyboard("{ArrowRight}");
  expect((screen.getByRole("radio", { name: /^Desk/ }) as HTMLInputElement).checked).toBe(true);
  expect(document.documentElement.dataset.skin).toBe("desk");
  expect(JSON.parse(localStorage.getItem(APPEARANCE_KEY)!).style).toBe("desk");
  expect(screen.getByRole("status").textContent).toContain("Saved on this device");
  stop();
});
it("still applies a style when device storage is blocked and explains the limit", async () => {
  setup(); const stop = appearanceStore.start();
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("Blocked"); });
  render(<AppearanceSettings />);
  await userEvent.click(screen.getByRole("radio", { name: /^Desk/ }));
  expect(document.documentElement.dataset.skin).toBe("desk");
  expect(screen.getByRole("status").textContent).toContain("this session");
  stop(); vi.restoreAllMocks();
});
