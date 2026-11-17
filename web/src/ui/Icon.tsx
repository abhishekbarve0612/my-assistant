import type { CSSProperties } from "react";

const paths = {
  send: <><path d="m21 3-6 18-4-8-8-4Z" /><path d="m11 13 10-10" /></>,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  plus: <><path d="M12 5v14M5 12h14" /><circle cx="12" cy="12" r="10" /></>,
  settings: <><path d="M4 6h7m5 0h4M4 12h2m5 0h9M4 18h10m5 0h1" /><circle cx="13" cy="6" r="2" /><circle cx="8" cy="12" r="2" /><circle cx="16" cy="18" r="2" /></>,
  chevron: <path d="m6 9 6 6 6-6" />,
  close: <path d="m6 6 12 12M6 18 18 6" />,
  aside: <><path d="M5 3h12l3 3v15H5Z" /><path d="M16 3v5h4M8 12h9M8 16h6" /></>,
  arrow: <><path d="M12 4v16m-6-6 6 6 6-6" /></>,
  menu: <><path d="M4 6h16M4 12h16M4 18h16" /></>,
  sidebar: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16" /></>,
  check: <path d="m5 12 4 4L19 6" />,
  leaf: <><path d="M20 4C8 2 2 9 6 16c7 5 15-1 14-12Z" /><path d="M4 21 15 10" /></>,
  today: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
  workspace: <><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" /></>,
  learning: <><path d="m2 8 10-5 10 5-10 5Z" /><path d="M6 10v6c4 3 8 3 12 0v-6M22 8v8" /></>,
  algorithm: <><rect x="9" y="2" width="6" height="6" rx="1" /><path d="M12 8v5M5 17v-4h14v4" /><rect x="2" y="17" width="6" height="5" rx="1" /><rect x="16" y="17" width="6" height="5" rx="1" /></>,
  project: <><rect x="3" y="7" width="18" height="14" rx="2" /><path d="M8 7V3h8v4M3 12c5 4 13 4 18 0M10 13v4h4v-4" /></>,
  library: <><path d="M4 19V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2Zm0 0a2 2 0 0 0 2 2h13" /><path d="M9 7h6" /></>,
  me: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
  inbox: <><path d="M3 13h5l1.5 3h5L16 13h5" /><path d="M5 5h14l2 8v6H3v-6Z" /></>,
  mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>,
  live: <path d="M3 10v4M7 7v10M11 4v16M15 8v8M19 6v12M23 11v2" />,
  logout: <><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10" /></>,
  thread: <><path d="M4 5h16v11H9l-5 4Z" /></>,
  pen: <><path d="m4 20 4-1 11-11-3-3L5 16Z" /><path d="m14 7 3 3" /></>,
  download: <><path d="M12 4v11m-5-5 5 5 5-5M5 20h14" /></>,
  timer: <><circle cx="12" cy="13" r="8" /><path d="M12 9v4l2 2M9 2h6" /></>,
  notebook: <><path d="M6 3h11a2 2 0 0 1 2 2v16H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" /><path d="M8 8h7M8 12h7" /></>,
  target: <><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="1" /></>,
  more: <><circle cx="5" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="19" cy="12" r="1.2" /></>,
  link: <><path d="M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1" /><path d="M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1" /></>,
} as const;
export type IconName = keyof typeof paths;
export function Icon({ name, size = 20, style }: { name: IconName; size?: number; style?: CSSProperties }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={style}>{paths[name]}</svg>;
}
export function BrandMark() {
  return <svg className="brand-mark" width="34" height="34" viewBox="0 0 40 40" aria-hidden="true"><path fill="#91a66b" d="M3 3h8a9 9 0 0 1 9 9v8h-8a9 9 0 0 1-9-9Z"/><path fill="#6f8648" d="M37 3h-8a9 9 0 0 0-9 9v8h8a9 9 0 0 0 9-9Z"/><path fill="#adbc91" d="M3 37h8a9 9 0 0 0 9-9v-8h-8a9 9 0 0 0-9 9Z"/><path fill="#839855" d="M37 37h-8a9 9 0 0 1-9-9v-8h8a9 9 0 0 1 9 9Z"/></svg>;
}
