import { createContext, createElement, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { getSettings } from "../../api/client";
import type { DeliverySettings } from "../../api/contracts";

export const SETTINGS_CHANGED = "assistant:settings-changed";

export function ownerDate(at: Date, timezone: string): string {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(at);
  const part = (kind: string) => parts.find((p) => p.type === kind)!.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** The browser's local date as YYYY-MM-DD. */
export function localDate(at = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}`;
}

export function addDays(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

function useClock(enabled: boolean) {
  const [timezone, setTimezone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => new Date());
  const [version, setVersion] = useState(0);
  const reader = useRef<AbortController | null>(null);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController(); reader.current = controller; setError(null);
    getSettings(controller.signal).then((settings) => {
      if (!controller.signal.aborted) {
        ownerDate(new Date(), settings.timezone);
        setTimezone(settings.timezone); setNow(new Date());
      }
    }).catch(() => { if (!controller.signal.aborted) { setTimezone(null); setError("Couldn't load your timezone. Date-based actions are paused until it can be checked."); } });
    return () => controller.abort();
  }, [enabled, version]);
  useEffect(() => {
    if (!enabled) return;
    const tick = () => setNow(new Date());
    const changed = (event: Event) => {
      const settings = (event as CustomEvent<DeliverySettings>).detail;
      try { ownerDate(new Date(), settings.timezone); reader.current?.abort(); setTimezone(settings.timezone); setError(null); tick(); }
      catch { reload(); }
    };
    const timer = window.setInterval(tick, 60_000);
    document.addEventListener("visibilitychange", tick);
    window.addEventListener(SETTINGS_CHANGED, changed);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", tick); window.removeEventListener(SETTINGS_CHANGED, changed); };
  }, [enabled, reload]);
  return { timezone, today: timezone ? ownerDate(now, timezone) : null, now, error, reload };
}

const OwnerClock = createContext<ReturnType<typeof useClock> | null>(null);
export function OwnerTimeProvider({ children }: { children: ReactNode }) {
  return createElement(OwnerClock.Provider, { value: useClock(true) }, children);
}

export function useOwnerTime() {
  const shared = useContext(OwnerClock);
  const isolated = useClock(shared === null);
  return shared ?? isolated;
}

/** The configured owner's day; null until known, never guessed from the browser. */
export function useLocalDate(): string | null {
  return useOwnerTime().today;
}
