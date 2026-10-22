import { useEffect, useRef, useState } from "react";

/**
 * Counts down from the seconds the server reported, using this device's monotonic clock only
 * for the time since that answer. The server owns the deadline, so a reload or a second device
 * shows the time that is really left. Calls `onZero` once when it reaches zero.
 */
export function useCountdown(seconds: number, running: boolean, onZero?: () => void): number {
  const [left, setLeft] = useState(seconds);
  const zero = useRef(onZero);
  zero.current = onZero;

  useEffect(() => {
    setLeft(seconds);
    if (!running) return;
    const from = performance.now();
    let fired = false;
    const tick = () => {
      const next = Math.max(0, seconds - Math.floor((performance.now() - from) / 1000));
      setLeft(next);
      if (next === 0 && !fired) { fired = true; zero.current?.(); }
    };
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [seconds, running]);

  return left;
}

export function formatClock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const rest = String(s % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}
