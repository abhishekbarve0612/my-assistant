import type { ButtonHTMLAttributes } from "react";

export function Button({ className = "", variant = "ghost", busy = false, busyContent = "inline", type = "button", children, disabled, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "ghost" | "primary" | "outline"; busy?: boolean; busyContent?: "inline" | "replace" }) {
  return <button {...props} type={type} disabled={disabled || busy} aria-busy={busy || undefined} className={`button button-${variant} ${className}`}>
    {busy && <span className="button-spinner" aria-hidden="true" />}{(!busy || busyContent === "inline") && children}
  </button>;
}
