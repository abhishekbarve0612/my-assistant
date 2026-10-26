import { useEffect, useState, type ReactNode } from "react";
import { Loading, Notice } from "./Notice";

/** A failed optional module stays inside its section; retry never reloads the owner's other drafts. */
export function DeferredPanel<T extends object>({ name, load, children }: { name: string; load: () => Promise<T>; children: (module: T) => ReactNode }) {
  const [result, setResult] = useState<
    | { load: () => Promise<T>; state: "ready"; module: T }
    | { load: () => Promise<T>; state: "failed" }
    | null
  >(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setResult(null);
    void Promise.resolve().then(load).then((module) => { if (active) setResult({ load, state: "ready", module }); }).catch(() => { if (active) setResult({ load, state: "failed" }); });
    return () => { active = false; };
  }, [load, attempt]);
  // React can reuse this panel between routes. Effects run after rendering, so
  // clearing the old module in the effect alone is too late to protect children.
  if (!result || result.load !== load) return <Loading label={`Loading ${name}…`} />;
  if (result.state === "failed") return <Notice notice={{ message: `Couldn't open ${name}. Your other sections still work.`, action: { label: `Retry ${name}`, run: () => setAttempt((value) => value + 1) } }} />;
  return <>{children(result.module)}</>;
}
