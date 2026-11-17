import { useEffect, useId, useRef, type ReactNode } from "react";
import { Button } from "./Button";
import { Icon } from "./Icon";

export function Dialog({ title, onClose, children, sheet = false, busy = false, open = true, className = "", dismissOnBackdrop = false }: { title: string; onClose: () => void; children: ReactNode; sheet?: boolean; busy?: boolean; open?: boolean; className?: string; dismissOnBackdrop?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const backdropStart = useRef(false);
  const outside = (dialog: HTMLDialogElement, x: number, y: number) => { const r = dialog.getBoundingClientRect(); return x < r.left || x > r.right || y < r.top || y > r.bottom; };
  const close = useRef(onClose); close.current = onClose;
  useEffect(() => {
    if (!open) return;
    const dialog = ref.current!;
    const trigger = document.activeElement;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    dialog.querySelector<HTMLButtonElement>("[data-close]")?.focus();
    return () => {
      if (typeof dialog.close === "function" && dialog.open) dialog.close();
      else dialog.removeAttribute("open");
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    };
  }, [open]);
  return <dialog ref={ref} className={`dialog ${sheet ? "dialog-sheet" : "dialog-confirm"} ${className}`} aria-labelledby={titleId}
    onPointerDown={event => { backdropStart.current = event.target === event.currentTarget && outside(event.currentTarget, event.clientX, event.clientY); }}
    onClick={event => { if (dismissOnBackdrop && !busy && backdropStart.current && event.target === event.currentTarget && outside(event.currentTarget, event.clientX, event.clientY)) close.current(); backdropStart.current = false; }}
    onCancel={(event) => { event.preventDefault(); if (!busy) close.current(); }}>
    <header className="dialog-header"><h2 id={titleId}>{title}</h2><Button data-close type="button" className="icon-button" aria-label={`Close ${title}`} onClick={onClose} disabled={busy}><Icon name="close" /></Button></header>
    <div className="dialog-body">{children}</div>
  </dialog>;
}
