import { afterEach } from "vitest";

// Each test gets a fresh browser profile; unmount/remount within a test keeps drafts.
afterEach(() => {
  if (typeof window !== "undefined") window.localStorage.clear();
});
