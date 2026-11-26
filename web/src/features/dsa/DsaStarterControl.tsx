import { useEffect, useRef, useState } from "react";
import { newRequestId } from "../../api/client";
import { getDsaStarter, startDsaStarter, type DsaStarter } from "../../api/dsa";
import { Button } from "../../ui/Button";

const waiting = (starter: DsaStarter | null) => starter?.state === "queued" || starter?.state === "running";

export function DsaStarterControl({ sessionId, code, onInsert }: { sessionId: string; code: string; onInsert: (text: string) => void }) {
  const [starter, setStarter] = useState<DsaStarter | null>(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const started = useRef<string | null>(null);
  const inserted = useRef<string | null>(null);
  const pending = waiting(starter);
  useEffect(() => {
    if (starting) return;
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async () => {
      try {
        const result = await getDsaStarter(sessionId, abort.signal);
        if (abort.signal.aborted) return;
        setStarter(result);
        setError("");
        if (waiting(result)) timer = setTimeout(() => void read(), 1500);
      } catch { /* The editor remains usable on servers without generated starters. */ }
    };
    if (pending) timer = setTimeout(() => void read(), 1500);
    else if (!starter) void read();
    return () => { abort.abort(); clearTimeout(timer); };
  }, [sessionId, pending, starter?.id, starting]);

  useEffect(() => {
    if (!starter?.code || starter.id === inserted.current) return;
    inserted.current = starter.id;
    if (!code.trim()) onInsert(starter.code);
  }, [starter, code, onInsert]);

  const start = async () => {
    if (starting || pending) return;
    const id = started.current ?? newRequestId();
    started.current = id;
    setStarting(true);
    setError("");
    try { setStarter(await startDsaStarter(sessionId, id)); started.current = null; }
    catch (err) { setError(err instanceof Error ? err.message : "Couldn’t generate starter code."); }
    finally { setStarting(false); }
  };

  return <>
    {!code.trim() && !starter?.code && <Button variant="outline" busy={starting || pending} onClick={() => void start()}>Generate starter code</Button>}
    {!code.trim() && starter?.code && <Button variant="outline" onClick={() => onInsert(starter.code!)}>Insert generated starter</Button>}
    {starter?.origin === "generated" && !!starter.code && <small className="muted">Generated method signature. Check it against the statement.</small>}
    {(error || starter?.message) && <p className="muted" role="status">{error || starter?.message}</p>}
  </>;
}
