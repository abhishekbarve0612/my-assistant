import { useRef, useState } from "react";
import { ApiError, newRequestId } from "../../api/client";
/** Keep a failed mutation's ID for a safe explicit retry, including uncertain network results. */
export function useOperation() {
  const ids = useRef(new Map<string, string>());
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const run = async (key: string, work: (id: string) => Promise<void>, success?: string) => {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(null); setSaved(null);
    const id = ids.current.get(key) ?? newRequestId(); ids.current.set(key, id);
    try { await work(id); ids.current.delete(key); if (success) setSaved(success); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Couldn't save that. Your input is still here; try again."); }
    finally { lock.current = false; setBusy(false); }
  };
  return { busy, error, saved, run };
}
