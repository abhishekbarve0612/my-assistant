// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useReminderNotifications } from "../useReminderNotifications";
import { FakeServer } from "../../../api/fake";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
it("does not display notifications from reads that finish after unmount", async () => {
  const notifications = vi.fn();
  vi.stubGlobal("Notification", class { static permission = "granted"; constructor(title: string) { notifications(title); } });
  const fake = new FakeServer();
  fake.learning.reminderSettings.browser_notifications = true;
  let finish: ((response: Response) => void) | undefined;
  vi.stubGlobal("fetch", (path: RequestInfo | URL, init?: RequestInit) => String(path).includes("/reminders?state=") ? new Promise<Response>((resolve) => { finish = resolve; }) : fake.fetch(path, init));
  const hook = renderHook(useReminderNotifications);
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  hook.unmount();
  await act(async () => { finish!(Response.json({ items: [{ id: "late", title: "A late reminder", channel_refs: { browser: true }, is_action: false }] })); });
  expect(notifications).not.toHaveBeenCalled();
  expect(localStorage.getItem("assistant.shown-reminders")).toBeNull();
});
