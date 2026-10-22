// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** A browser with push: one service worker whose push manager hands out one subscription. */
function stubPushBrowser(permission: NotificationPermission = "granted") {
  let current: PushSubscription | null = null;
  const pushManager = {
    getSubscription: async () => current,
    subscribe: async (options: PushSubscriptionOptionsInit) => {
      current = {
        endpoint: "https://fcm.googleapis.com/fcm/send/device-1",
        options: { applicationServerKey: (options.applicationServerKey as Uint8Array).buffer },
        toJSON: () => ({ endpoint: "https://fcm.googleapis.com/fcm/send/device-1", keys: { p256dh: "p", auth: "a" } }),
        unsubscribe: async () => { current = null; return true; },
      } as unknown as PushSubscription;
      return current;
    },
  };
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", { requestPermission: async () => permission });
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { ready: Promise.resolve({ pushManager }) } });
}

const seed = () => "/settings";

describe("Phone notifications", () => {
  it("turns notifications on for this device, sends a test, and turns them off", async () => {
    stubPushBrowser();
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, seed);
    const section = await screen.findByRole("region", { name: "Phone notifications" });
    await user.click(await within(section).findByRole("button", { name: "Turn on for this device" }));
    expect(await within(section).findByText("On for this device.")).toBeTruthy();
    expect(fake.pushEndpoints.size).toBe(1);

    await user.click(within(section).getByRole("button", { name: "Send a test" }));
    expect(await within(section).findByText("Sent to 1 device.")).toBeTruthy();

    await user.click(within(section).getByRole("button", { name: "Turn off on this device" }));
    expect(await within(section).findByText("Off for this device.")).toBeTruthy();
    expect(fake.pushEndpoints.size).toBe(0);
  });

  it("explains blocked notifications without subscribing", async () => {
    stubPushBrowser("denied");
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, seed);
    const section = await screen.findByRole("region", { name: "Phone notifications" });
    await user.click(await within(section).findByRole("button", { name: "Turn on for this device" }));
    expect(await within(section).findByText(/Notifications are blocked/)).toBeTruthy();
    expect(fake.pushEndpoints.size).toBe(0);
  });
});
