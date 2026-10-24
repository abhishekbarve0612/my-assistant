import { useEffect } from "react";
import { getReminderSettings, listReminders } from "../../api/client";

const POLL_MS = 60_000;
const SHOWN_KEY = "assistant.shown-reminders";

function shown(): Set<string> {
  try { return new Set(JSON.parse(localStorage.getItem(SHOWN_KEY) ?? "[]") as string[]); }
  catch { return new Set(); }
}

function remember(ids: Set<string>) {
  try { localStorage.setItem(SHOWN_KEY, JSON.stringify([...ids].slice(-200))); } catch { /* storage may be unavailable */ }
}

/**
 * Shows delivered reminders as browser notifications while the app is open, when the owner
 * turned that on and the browser allows it. Held reminders (over the daily cap) never notify.
 */
export function useReminderNotifications() {
  useEffect(() => {
    if (typeof Notification === "undefined") return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let live = true;
    const controller = new AbortController();
    const tick = async () => {
      try {
        const settings = await getReminderSettings(controller.signal);
        if (!live) return;
        if (settings.browser_notifications && Notification.permission === "granted") {
          const seen = shown();
          const reminders = await listReminders("delivered", controller.signal);
          if (!live || Notification.permission !== "granted") return;
          for (const reminder of reminders) {
            if (!reminder.channel_refs.browser || seen.has(reminder.id)) continue;
            new Notification(reminder.title, { tag: reminder.id, body: reminder.is_action ? "Open Today to start, make it smaller, or move it." : undefined });
            seen.add(reminder.id);
          }
          remember(seen);
        }
      } catch { /* the next tick tries again */ }
      if (live) timer = setTimeout(() => void tick(), POLL_MS);
    };
    void tick();
    return () => { live = false; controller.abort(); clearTimeout(timer); };
  }, []);
}
