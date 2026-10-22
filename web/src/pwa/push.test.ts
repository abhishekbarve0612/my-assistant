import { describe, expect, it } from "vitest";
import { FAKE_PUSH_KEY } from "../api/fake";
import { keyBytes, pushSupport } from "./push";

const env = (userAgent: string, apis: string[]) => ({
  window: Object.fromEntries(apis.map((name) => [name, {}])) as unknown as Window,
  navigator: { userAgent, ...(apis.includes("serviceWorker") ? { serviceWorker: {} } : {}) } as unknown as Navigator,
});

describe("push support", () => {
  it("is available where the browser has a push manager", () => {
    expect(pushSupport(env("Mozilla/5.0 (Linux; Android 14) Chrome/130", ["serviceWorker", "PushManager", "Notification"]))).toBe("supported");
  });

  it("asks iPhone users to add the app to the Home Screen first", () => {
    expect(pushSupport(env("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari", ["serviceWorker"]))).toBe("needs-install");
  });

  it("says when a browser can't do it", () => {
    expect(pushSupport(env("Mozilla/5.0 (X11; Linux) Firefox/1", []))).toBe("unsupported");
  });
});

describe("the server key", () => {
  it("decodes base64url into the 65-byte point the browser expects", () => {
    const bytes = keyBytes(FAKE_PUSH_KEY);
    expect(bytes).toHaveLength(65);
    expect(bytes[0]).toBe(4);
    expect(bytes[64]).toBe(64);
  });
});
