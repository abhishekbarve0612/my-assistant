// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { addSource, UNAUTHENTICATED } from "./client";

afterEach(() => vi.unstubAllGlobals());
it("passes cancellation and keeps upload retries explicit", async () => {
  const controller = new AbortController();
  const fetcher = vi.fn().mockRejectedValue(new TypeError("Network lost"));
  vi.stubGlobal("fetch", fetcher);
  await expect(addSource("workspace", { text: "A source" }, "stable-request", controller.signal)).rejects.toMatchObject({ code: "offline" });
  expect(fetcher).toHaveBeenCalledOnce();
  const init = fetcher.mock.calls[0][1];
  expect(init.signal).toBe(controller.signal);
  expect(init.body.get("request_id")).toBe("stable-request");
  expect(init.headers["Content-Type"]).toBeUndefined();
});
it("handles expired upload sessions through the app's normal sign-in event", async () => {
  const expired = vi.fn();
  window.addEventListener(UNAUTHENTICATED, expired);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ code: "unauthenticated", message: "Sign in again." }, { status: 401 })));
  try {
    await expect(addSource("workspace", { text: "Retained draft" }, "request")).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledOnce();
  } finally { window.removeEventListener(UNAUTHENTICATED, expired); }
});
