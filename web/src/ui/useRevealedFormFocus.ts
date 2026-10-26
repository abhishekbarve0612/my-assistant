import { useLayoutEffect, useRef } from "react";

/** Deliberately revealed forms get focus; an initially recovered form does not steal it. */
export function useRevealedFormFocus<T extends HTMLElement = HTMLDivElement>(open: boolean, focusRequest = 0) {
  const contentRef = useRef<T>(null);
  const triggerRef = useRef<HTMLDivElement>(null);
  const previous = useRef({ open, focusRequest });
  useLayoutEffect(() => {
    const before = previous.current;
    previous.current = { open, focusRequest };
    if (open && (!before.open || before.focusRequest !== focusRequest)) {
      contentRef.current?.querySelector<HTMLElement>("textarea:not(:disabled), input:not(:disabled), select:not(:disabled)")?.focus({ preventScroll: true });
      contentRef.current?.scrollIntoView({ block: "start" });
    } else if (!open && before.open) triggerRef.current?.querySelector("button")?.focus();
  }, [open, focusRequest]);
  return { contentRef, triggerRef };
}
