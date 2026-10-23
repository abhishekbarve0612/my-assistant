import { useCallback, useEffect, useRef, useState, type SetStateAction } from "react";

const PREFIX = "assistant:draft:v1:";
type Validator<T> = (value: unknown) => value is T;
export type DraftStatus = "saved" | "empty" | "unavailable";
// Keep work recoverable within this running app if local storage is blocked or full.
const fallback = new Map<string, unknown>();
const removed = new Set<string>();

function load<T>(key: string, validate: Validator<T>): { value: T | null; failed: boolean } {
  if (removed.has(key)) return { value: null, failed: false };
  if (fallback.has(key)) {
    const value = fallback.get(key);
    return { value: validate(value) ? value : null, failed: true };
  }
  try {
    const raw = window.localStorage.getItem(PREFIX + key);
    if (raw === null) return { value: null, failed: false };
    const parsed: unknown = JSON.parse(raw);
    if (parsed && typeof parsed === "object" && "version" in parsed && parsed.version === 1 && "value" in parsed && validate(parsed.value)) {
      return { value: parsed.value, failed: false };
    }
  } catch (error) {
    // A malformed draft is ignored; unavailable browser storage is reported to the owner.
    return { value: null, failed: !(error instanceof SyntaxError) };
  }
  return { value: null, failed: false };
}

export function readDraft<T>(key: string, validate: Validator<T>): T | null {
  return load(key, validate).value;
}

export function writeDraft<T>(key: string, value: T): boolean {
  removed.delete(key);
  try {
    window.localStorage.setItem(PREFIX + key, JSON.stringify({ version: 1, value }));
    fallback.delete(key);
    return true;
  } catch {
    fallback.set(key, value);
    return false;
  }
}

export function removeDraft(key: string): boolean {
  fallback.delete(key);
  try {
    window.localStorage.removeItem(PREFIX + key);
    removed.delete(key);
    return true;
  } catch {
    removed.add(key);
    return false;
  }
}

/** Local recovery only: this does not save a note or send anything to a model. */
export function useStoredDraft<T>(key: string, initial: T, validate: Validator<T>) {
  const initialRef = useRef(initial);
  initialRef.current = initial;
  const validatorRef = useRef(validate);
  validatorRef.current = validate;
  const read = () => {
    const stored = load(key, validatorRef.current);
    return {
      value: stored.value ?? initialRef.current,
      recovered: stored.value !== null,
      status: (stored.failed ? "unavailable" : stored.value !== null ? "saved" : "empty") as DraftStatus,
    };
  };
  const [state, setState] = useState(read);
  const current = useRef(state.value);
  const activeKey = useRef(key);

  useEffect(() => {
    if (activeKey.current === key) return;
    activeKey.current = key;
    const next = read();
    current.current = next.value;
    setState(next);
  }, [key]); // Initial/validator changes never replace someone's unfinished work.

  const setValue = useCallback((update: SetStateAction<T>) => {
    const value = typeof update === "function" ? (update as (previous: T) => T)(current.current) : update;
    current.current = value;
    const saved = writeDraft(key, value);
    setState(previous => ({ value, recovered: previous.recovered, status: saved ? "saved" : "unavailable" }));
  }, [key]);

  const clear = useCallback(() => {
    const persisted = load(key, validatorRef.current).value;
    // A second tab may have written a newer draft. Clearing this tab must not erase it.
    const same = persisted === null || JSON.stringify(persisted) === JSON.stringify(current.current);
    const cleared = same ? removeDraft(key) : true;
    current.current = initialRef.current;
    setState({ value: initialRef.current, recovered: false, status: cleared ? "empty" : "unavailable" });
  }, [key]);

  useEffect(() => {
    const guard = (event: BeforeUnloadEvent) => {
      if (state.status !== "unavailable" || JSON.stringify(current.current) === JSON.stringify(initialRef.current)) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [state.status]);

  return { ...state, setValue, clear };
}
