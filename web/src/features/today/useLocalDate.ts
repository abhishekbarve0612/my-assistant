import { useEffect, useState } from "react";

/** The browser's local date as YYYY-MM-DD. */
export function localDate(at = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}`;
}

export function addDays(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number);
  return localDate(new Date(y, m - 1, d + days));
}

/** Today's local date, updated when midnight passes so Today reopens the new day's plan. */
export function useLocalDate(): string {
  const [today, setToday] = useState(localDate);
  useEffect(() => {
    const timer = setInterval(() => setToday((current) => (current === localDate() ? current : localDate())), 60_000);
    return () => clearInterval(timer);
  }, []);
  return today;
}
