import { useEffect, useState, type ReactNode } from "react";
import { Loading, Notice } from "./Notice";

/** A failed optional module stays inside its section; retry never reloads the owner's other drafts. */
export function DeferredPanel<T extends object>({ name, load, children }: { name: string; load: () => Promise<T>; children: (module: T) => ReactNode }) {
  const [module, setModule] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setFailed(false); setModule(null);
    void Promise.resolve().then(load).then((loaded) => { if (active) setModule(() => loaded); }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [load, attempt]);
  if (failed) return <Notice notice={{ message: `Couldn't open ${name}. Your other sections still work.`, action: { label: `Retry ${name}`, run: () => setAttempt((value) => value + 1) } }} />;
  return module ? <>{children(module)}</> : <Loading label={`Loading ${name}…`} />;
}
