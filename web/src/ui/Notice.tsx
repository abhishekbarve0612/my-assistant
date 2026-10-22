import type { ReactNode } from "react";
import { Button } from "./Button";

export interface NoticeState { message: string; action?: { label: string; run: () => void } }

/** An inline problem report. It says what happened and, when useful, offers one next step. */
export function Notice({ notice, tone = "error", children }: { notice: NoticeState | null; tone?: "error" | "info"; children?: ReactNode }) {
  if (!notice) return null;
  return <div className={`notice notice-${tone}`} role={tone === "error" ? "alert" : "status"}>
    <p>{notice.message}{children}</p>
    {notice.action && <Button type="button" variant="outline" onClick={notice.action.run}>{notice.action.label}</Button>}
  </div>;
}

/** A centred placeholder for loading, empty, and unavailable views. */
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty-state">
    <h2>{title}</h2>
    {children && <p>{children}</p>}
    {action}
  </div>;
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div className="page-loading" role="status"><span className="loading-mark" aria-hidden="true" /><span>{label}</span></div>;
}
