import { useCallback, useEffect, useRef } from "react";

const CLAIM = "assistant:microphone-owner";
/** Notes and chat share the device microphone, including when both editors are mounted. */
export function useMicrophoneOwner(owner: string, cancel: () => void) {
  const stop = useRef(cancel); stop.current = cancel;
  useEffect(() => {
    const changed = (event: Event) => { if ((event as CustomEvent<string>).detail !== owner) stop.current(); };
    window.addEventListener(CLAIM, changed);
    return () => window.removeEventListener(CLAIM, changed);
  }, [owner]);
  return useCallback(() => window.dispatchEvent(new CustomEvent(CLAIM, { detail: owner })), [owner]);
}
