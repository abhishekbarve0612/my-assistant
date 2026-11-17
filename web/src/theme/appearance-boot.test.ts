// @vitest-environment jsdom
import boot from "../../public/appearance-boot.js?raw";
import { expect, it } from "vitest";
import { APPEARANCE_KEY, STYLES } from "./appearance";
const runBoot = new Function("document", "localStorage", "window", boot);
for (const style of STYLES) it(`restores ${style.name} before the React bundle runs`, () => {
  const root = { dataset: {} as Record<string, string>, style: {} as Record<string, string> };
  runBoot({ documentElement: root }, { getItem: (key: string) => key === APPEARANCE_KEY ? JSON.stringify({ style: style.id, mode: "system" }) : null }, { matchMedia: () => ({ matches: true }) });
  expect(root.dataset).toEqual({ skin: style.id, mode: "dark" });
  expect(root.style.colorScheme).toBe("dark");
});
it("opens an old saved color theme in Rooms", () => {
  const root = { dataset: {} as Record<string, string>, style: {} as Record<string, string> };
  runBoot({ documentElement: root }, { getItem: () => JSON.stringify({ theme: "cobalt", mode: "light" }) }, {});
  expect(root.dataset).toEqual({ skin: "rooms", mode: "light" });
});
it("opens safely with blocked storage and without a color-scheme media API", () => {
  const root = { dataset: {}, style: {} };
  runBoot({ documentElement: root }, { getItem() { throw new Error("Blocked"); } }, {});
  expect(root.dataset).toEqual({ skin: "rooms", mode: "light" });
});
